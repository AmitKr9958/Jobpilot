"""Bulk application-link ingestion.

Turns a pasted list of job URLs (one per line, or CSV-ish) into rows the
human-assisted queue can consume. Deliberately pure: no database, no network,
no FastAPI — so it is cheap to unit-test and safe to import anywhere.

Rules that matter:
* only absolute http(s) URLs are accepted;
* tracking parameters and fragments are stripped before dedupe, so the same
  posting pasted twice (with different utm_* tags) is one item;
* the portal is inferred from the host, and the board slug is used as a company
  hint when the host exposes one (Workday, Greenhouse, Lever, Ashby, ...);
* unknown hosts are kept as "company site" rather than dropped — an unknown link
  is still a link the user asked to apply to.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# (portal, host suffix) — longest suffix wins
PORTAL_HOSTS: List[tuple[str, str]] = [
    ("workday", "myworkdayjobs.com"),
    ("workday", "myworkdaysite.com"),
    ("workday", "workday.com"),
    ("greenhouse", "greenhouse.io"),
    ("lever", "lever.co"),
    ("ashby", "ashbyhq.com"),
    ("smartrecruiters", "smartrecruiters.com"),
    ("icims", "icims.com"),
    ("taleo", "taleo.net"),
    ("oracle", "oraclecloud.com"),
    ("workable", "workable.com"),
    ("jobvite", "jobvite.com"),
    ("recruitee", "recruitee.com"),
    ("teamtailor", "teamtailor.com"),
    ("breezy", "breezy.hr"),
    ("bamboohr", "bamboohr.com"),
    ("successfactors", "successfactors.com"),
    ("phenom", "phenompeople.com"),
    ("eightfold", "eightfold.ai"),
]

TRACKING_PREFIXES = (
    "utm_", "gclid", "fbclid", "msclkid", "ref", "ref_", "referrer",
    "source", "src", "trk", "tracking", "lever-source", "gh_src", "jobid",
)

_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_TRAILING = ".,;:)]}'\"" 

DEFAULT_PORTAL = "company site"


def _strip_trailing(raw: str) -> str:
    url = raw.strip()
    while url and url[-1] in _TRAILING:
        url = url[:-1]
    return url


def canonical_url(url: str) -> str:
    """Stable identity for a posting: no fragment, no tracking, no trailing slash."""
    parts = urlsplit(_strip_trailing(url))
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        raise ValueError("url must be an absolute http(s) URL")
    host = parts.netloc.lower()
    path = parts.path.rstrip("/") or ""
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not any(k.lower() == p or k.lower().startswith(p) for p in TRACKING_PREFIXES)
    ]
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(query), ""))


def classify_portal(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    best: Optional[tuple[str, str]] = None
    for portal, suffix in PORTAL_HOSTS:
        if host == suffix or host.endswith("." + suffix):
            if best is None or len(suffix) > len(best[1]):
                best = (portal, suffix)
    return best[0] if best else DEFAULT_PORTAL


def company_hint(url: str, portal: Optional[str] = None) -> Optional[str]:
    """Best-effort employer name from the URL only — never guesses beyond the slug."""
    parts = urlsplit(url)
    host = parts.netloc.lower()
    segments = [s for s in parts.path.split("/") if s]
    portal = portal or classify_portal(url)

    def pretty(slug: str) -> Optional[str]:
        slug = slug.split(".")[0]
        slug = re.sub(r"[_\-]+", " ", slug).strip()
        if not slug or slug.lower() in {"www", "jobs", "careers", "en", "app", "apply"}:
            return None
        return " ".join(w.capitalize() for w in slug.split())

    if portal == "workday":
        return pretty(host.split(".")[0])
    if portal in {"greenhouse", "lever", "ashby"} and segments:
        return pretty(segments[0])
    if portal == "teamtailor" and segments:
        return pretty(host.split(".")[0])
    return None


def extract_urls(text: str) -> List[str]:
    """Every http(s) URL in the text, in order, de-duplicated after canonicalisation."""
    seen: set[str] = set()
    out: List[str] = []
    for raw in _URL_RE.findall(text or ""):
        candidate = _strip_trailing(raw)
        try:
            key = canonical_url(candidate)
        except ValueError:
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(candidate)
    return out


def build_rows(text: str = "", urls: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Rows ready for assisted.import_items(); one per unique posting."""
    items: List[str] = []
    if urls:
        for u in urls:
            try:
                canonical_url(str(u))
            except ValueError:
                continue
            items.append(str(u))
    if text:
        items.extend(extract_urls(text))

    seen: set[str] = set()
    rows: List[Dict[str, Any]] = []
    for url in items:
        try:
            key = canonical_url(url)
        except ValueError:
            continue
        if key in seen:
            continue
        seen.add(key)
        portal = classify_portal(url)
        rows.append(
            {
                "url": url,
                "portal_type": portal,
                "company": company_hint(url, portal),
                "title": None,
                "external_id": None,
                "match_score": None,
            }
        )
    return rows


def summarize(rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in rows:
        portal = str(row.get("portal_type") or DEFAULT_PORTAL)
        counts[portal] = counts.get(portal, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
