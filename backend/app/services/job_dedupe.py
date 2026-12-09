"""Conservative cross-provider job deduplication.

Identifies likely duplicates without merging distinct vacancies. All decisions
are evidence-based and conservative:

* exact URL / (source, extern_id)  -> EXACT
* same company + same normalized title + compatible location + similar
  description -> HIGH (auto-merge candidate)
* weighted fuzzy similarity -> REVIEW (must not auto-merge)
* anything weaker -> SEPARATE

Locations that differ (for example Delhi vs Hyderabad) prevent automatic
merging even when titles are identical. No database writes happen here; callers
decide what to do with the evidence.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "referrer", "source", "trk", "trackingid", "gh_src", "lever-source",
    "src", "campaignid", "fbclid", "gclid", "mc_cid", "mc_eid",
}

COMPANY_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "pvt", "private", "plc", "gmbh", "co", "company",
}

TITLE_ABBREVIATIONS = {
    "sr": "senior", "snr": "senior", "jr": "junior", "dev": "developer",
    "eng": "engineer", "mgr": "manager", "dir": "director", "vp": "vice president",
    "bi": "business intelligence", "ml": "machine learning", "qa": "quality assurance",
    "sde": "software development engineer", "pm": "product manager",
}

SENIORITY_WORDS = {
    "senior", "lead", "principal", "staff", "junior", "associate", "head",
    "manager", "director", "vp", "chief", "intern", "trainee",
}

AUTO_MERGE_THRESHOLD = 0.88
REVIEW_THRESHOLD = 0.72


@dataclass
class PairAssessment:
    decision: str  # exact | high | review | separate
    score: float
    evidence: list[str] = field(default_factory=list)


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = text.replace("&", " and ").replace("/", " ")
    text = re.sub(r"[^a-z0-9+#.\s-]", " ", text)
    text = re.sub(r"[\s_-]+", " ", text)
    return text.strip()


def normalize_company(value: Any) -> str:
    tokens = normalize_text(value).split()
    while tokens and tokens[-1].rstrip(".") in COMPANY_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def normalize_title(value: Any) -> str:
    tokens = []
    for token in normalize_text(value).split():
        token = token.strip(".")
        tokens.append(TITLE_ABBREVIATIONS.get(token, token))
    text = " ".join(tokens)
    text = re.sub(r"\b(remote|hybrid|onsite|on site)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def title_seniority(value: Any) -> str:
    tokens = set(normalize_title(value).split())
    found = sorted(tokens & SENIORITY_WORDS)
    return found[0] if found else ""


def normalize_location(value: Any) -> str:
    text = normalize_text(value)
    # Drop common country / region noise so "Noida, India" == "Noida".
    for noise in ("india", "usa", "united states", "uk", "united kingdom", "canada"):
        text = re.sub(rf"\b{noise}\b", " ", text)
    tokens = [t for t in text.split() if t not in {"remote", "hybrid", "onsite", "on", "site"}]
    return " ".join(tokens).strip()


def locations_compatible(a: Any, b: Any) -> bool:
    na, nb = normalize_location(a), normalize_location(b)
    if not na or not nb:
        return True  # unknown location is not evidence of a different vacancy
    if normalize_text(a) == normalize_text(b):
        return True
    if "remote" in normalize_text(a) or "remote" in normalize_text(b):
        return True
    # Require at least one shared city token; different cities stay separate.
    return bool(set(na.split()) & set(nb.split()))


def canonical_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw.lower()
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in TRACKING_PARAMS]
    path = re.sub(r"/+$", "", parts.path) or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def text_similarity(a: Any, b: Any) -> float:
    left = normalize_text(a)
    right = normalize_text(b)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def token_similarity(a: Any, b: Any) -> float:
    left = set(normalize_text(a).split())
    right = set(normalize_text(b).split())
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _job_field(job: Any, name: str) -> Any:
    value = job.get(name) if isinstance(job, dict) else getattr(job, name, None)
    if name == "company_name" and not value and not isinstance(job, dict):
        company = getattr(job, "company", None)
        value = getattr(company, "name", None) if company is not None else None
    return value


def assess_pair(left: Any, right: Any) -> PairAssessment:
    """Assess whether two job records are the same vacancy."""
    url_a, url_b = canonical_url(_job_field(left, "url")), canonical_url(_job_field(right, "url"))
    if url_a and url_a == url_b:
        return PairAssessment("exact", 1.0, ["identical canonical URL"])

    ext_a, ext_b = _job_field(left, "extern_id"), _job_field(right, "extern_id")
    src_a, src_b = _job_field(left, "source"), _job_field(right, "source")
    if ext_a and ext_b and src_a and src_a == src_b and str(ext_a) == str(ext_b):
        return PairAssessment("exact", 1.0, ["identical source + external job id"])

    title_a, title_b = _job_field(left, "title"), _job_field(right, "title")
    company_a, company_b = _job_field(left, "company_name"), _job_field(right, "company_name")
    loc_a, loc_b = _job_field(left, "location"), _job_field(right, "location")
    desc_a, desc_b = _job_field(left, "job_description"), _job_field(right, "job_description")

    company_sim = max(
        text_similarity(normalize_company(company_a), normalize_company(company_b)),
        token_similarity(normalize_company(company_a), normalize_company(company_b)),
    )
    title_sim = text_similarity(normalize_title(title_a), normalize_title(title_b))
    desc_sim = text_similarity(desc_a, desc_b)
    same_location = locations_compatible(loc_a, loc_b)
    seniority_a, seniority_b = title_seniority(title_a), title_seniority(title_b)

    evidence: list[str] = []

    strong_company_title = company_sim >= 0.9 and title_sim >= 0.92
    if strong_company_title and same_location and desc_sim >= 0.6:
        evidence = [
            f"company similarity {company_sim:.2f}",
            f"title similarity {title_sim:.2f}",
            "compatible location",
            f"description similarity {desc_sim:.2f}",
        ]
        return PairAssessment("high", round(0.5 * title_sim + 0.3 * desc_sim + 0.1 * company_sim + 0.1 * (1 if same_location else 0), 4), evidence)

    score = 0.35 * title_sim + 0.30 * desc_sim + 0.20 * company_sim + 0.15 * (1.0 if same_location else 0.0)

    if not same_location:
        evidence.append("different location")
    if seniority_a and seniority_b and seniority_a != seniority_b:
        evidence.append(f"seniority differs ({seniority_a} vs {seniority_b})")
    if title_sim < 0.6:
        evidence.append("titles differ materially")

    # Never auto-merge on title alone, and never across conflicting locations.
    if same_location and strong_company_title and score >= AUTO_MERGE_THRESHOLD:
        return PairAssessment("high", round(score, 4), evidence + [
            f"weighted similarity {score:.2f}",
        ])
    if score >= REVIEW_THRESHOLD and same_location:
        return PairAssessment("review", round(score, 4), evidence + [f"weighted similarity {score:.2f}"])
    return PairAssessment("separate", round(score, 4), evidence + [f"weighted similarity {score:.2f}"])


def find_duplicates(job: Any, candidates: Iterable[Any], *, minimum: str = "review") -> list[dict[str, Any]]:
    """Return candidate duplicates ordered by confidence (no merging happens)."""
    allowed = {"review": {"exact", "high", "review"}, "high": {"exact", "high"}, "exact": {"exact"}}[minimum]
    out: list[dict[str, Any]] = []
    for candidate in candidates:
        assessment = assess_pair(job, candidate)
        if assessment.decision not in allowed:
            continue
        out.append(
            {
                "job": candidate,
                "decision": assessment.decision,
                "score": assessment.score,
                "evidence": assessment.evidence,
            }
        )
    out.sort(key=lambda item: item["score"], reverse=True)
    return out
