"""Structured resume parsing: personal info, employment history, education.

Deterministic extraction from PDF/DOCX/TXT. Employment is parsed as *blocks*
(a header that may span up to three lines, plus its bullet points) so that
multi-employer resumes are split into individual jobs instead of collapsing
into one string. Dates are normalized to ``YYYY-MM`` when reliably parseable;
uncertainty is preserved in ``date_confidence`` and nothing is invented.
"""

from __future__ import annotations

import io
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from .resume import _HEADING_ALIASES, _match_heading, _split_skills

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

# Bullet glyphs that real PDFs/DOCX files emit. Includes the Private Use Area
# glyph (U+F0B7) that common PDF bullet fonts map to, the standard bullets, and
# the mojibake runs produced when Latin-1 bytes are decoded as UTF-8 upstream.
BULLET_CHARS = "\u2022\u25cf\u25aa\u25e6\u2023\u2043\u00b7\u25a0\u25a1\u2756\u2013\u2014*-"
BULLET_MOJIBAKE = ("\u00e2\u20ac\u00a2", "\u00c2\u00b7", "\u00e2\u20ac\u00a6")

# Full dates first so ``2019-01-15`` is consumed whole before the looser
# year-month patterns get a chance to match ``2019-01`` inside it.
_ISO_DATE = re.compile(
    r"(?<!\d)(?P<y>19\d{2}|20\d{2})[-/.](?P<m>0?[1-9]|1[0-2])"
    r"[-/.](?P<d>0?[1-9]|[12]\d|3[01])(?!\d)"
)
DATE_PATTERNS = [
    _ISO_DATE,
    re.compile(r"(?<!\d)(?P<y>19\d{2}|20\d{2})\s*[-/.]\s*(?P<m>0?[1-9]|1[0-2])(?!\d)"),
    re.compile(r"(?<!\d)(?P<m>0?[1-9]|1[0-2])\s*[-/.]\s*(?P<y>19\d{2}|20\d{2})(?!\d)"),
    re.compile(
        r"(?<![A-Za-z])(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"\s*[-.,' ]*\s*(?P<y>19\d{2}|20\d{2})(?!\d)",
        re.I,
    ),
]
YEAR_ONLY = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")

CURRENT_RE = re.compile(r"\b(present|current|now|till date|to date|ongoing|date)\b", re.I)

_ORG_SUFFIX = re.compile(
    r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|company|co\.|"
    r"technologies|solutions|systems|services|consulting|group|analytics|labs|"
    r"software|infotech|enterprises|industries|associates|partners)\b",
    re.I,
)
_MONTH_WORD = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", re.I
)
# Sentence starters that can appear in a responsibility bullet. Used to avoid
# promoting a responsibility line that happens to contain a year range and a
# job-title word into a fabricated employer.
_ACTION_WORDS = (
    "built", "led", "own", "owned", "reduced", "process", "processed", "delivered",
    "managed", "automated", "improved", "created", "designed", "developed",
    "implemented", "migrated", "supported", "handled", "responsible", "performed",
    "analyzed", "reported", "maintained", "achieved", "increased", "saved",
    "launched", "drove", "partnered", "mentored", "collaborated", "optimized",
)
_HEADER_SEPARATORS = (" | ", " - ", " \u2013 ", " \u2014 ", " at ", ", ")

TITLE_WORDS = re.compile(
    r"\b(senior|sr\.?|junior|jr\.?|lead|manager|engineer|developer|analyst|consultant|"
    r"architect|director|head|intern|internship|associate|specialist|administrator|"
    r"scientist|designer|officer|president|vp|vice president|programmer|technician|"
    r"coordinator|executive|accountant|recruiter|writer|editor|marketer|strategist|"
    r"supervisor|principal|staff|chief|founder|owner|partner|advisor|trainee|apprentice)\b",
    re.I,
)

TECH_WORDS = [
    "Power BI", "DAX", "Power Query", "SQL Server", "SQL", "T-SQL", "Python", "Tableau",
    "Microsoft Fabric", "Azure", "AWS", "GCP", "Snowflake", "dbt", "Airflow",
    "Spark", "Kafka", "Docker", "Kubernetes", "Excel", "R", "Java", "Scala",
    "Looker", "Qlik", "SAP", "Oracle", "PostgreSQL", "MySQL", "MongoDB", "Git",
    "Machine Learning", "Deep Learning", "TensorFlow", "PyTorch", "Pandas", "NumPy",
    "JavaScript", "TypeScript", "React", "Node.js", "C#", ".NET", "Go", "Rust",
    "HTML", "CSS", "REST", "GraphQL", "Linux", "Bash", "Jenkins", "Terraform",
    "Jira", "Confluence", "Salesforce", "HubSpot", "Figma", "Sketch",
]
# Longest names first so "Power BI" wins over "R"/"Go" substring noise.
_TECH_SORTED = sorted(TECH_WORDS, key=len, reverse=True)

METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s?%|\$\s?\d+(?:[.,]\d+)?\s?[KMB]?\b|\b\d+(?:[.,]\d+)?\s?[KMB]\b",
    re.I,
)

LOCATION_HINT = re.compile(
    r"\b(remote|hybrid|onsite|on-site|india|usa|united states|uk|canada|australia|"
    r"singapore|germany|france|netherlands|dubai|uae|bangalore|bengaluru|mumbai|delhi|"
    r"noida|gurugram|gurgaon|pune|hyderabad|chennai|kolkata|ahmedabad|jaipur|"
    r"new york|london|berlin|toronto|sydney|tokyo|california|texas)\b",
    re.I,
)

ACHIEVEMENT_WORDS = (
    "award", "recognition", "honor", "honour", "won ", "achieved", "promoted",
    "increased", "reduced", "improved", "saved", "delivered", "led ",
)
PROJECT_WORDS = (
    "project:", "project ", "implementation", "migration", "rollout", "dashboard",
    "platform", "built ", "designed ", "developed ",
)

_EDUCATION_DEGREE = re.compile(
    r"\b(b\.?tech|m\.?tech|b\.?e\b|m\.?e\b|bachelor|master|mba|b\.?sc|m\.?sc|"
    r"b\.?com|m\.?com|ph\.?d|doctorate|diploma|associate degree|high school|"
    r"intermediate|12th|10th|graduation)\b",
    re.I,
)


# ---------------------------------------------------------------------------
# Document text extraction
# ---------------------------------------------------------------------------
def extract_text(data: bytes, file_type: str) -> str:
    """Extract plain text from PDF/DOCX/TXT bytes (multi-page aware)."""
    ext = (file_type or "").lower().lstrip(".")
    if ext == "pdf":
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(data)) as pdf:
                pages = [(page.extract_text() or "") for page in pdf.pages]
            text = "\n".join(pages)
            if text.strip():
                return text
        except Exception:
            pass
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if ext == "docx":
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = docx.Document(io.BytesIO(data))
        # Walk the document body in order so tables keep their place relative to
        # the surrounding paragraphs (``doc.paragraphs`` + ``doc.tables`` would
        # move every table row to the end of the document).
        parts = []
        for child in doc.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                paragraph = Paragraph(child, doc)
                if paragraph.text and paragraph.text.strip():
                    parts.append(paragraph.text)
            elif tag == "tbl":
                table = Table(child, doc)
                for row in table.rows:
                    row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_txt:
                        parts.append(row_txt)
        return "\n".join(parts)
    if ext == "txt":
        return data.decode("utf-8-sig", errors="replace")
    raise ValueError(f"Unsupported resume file type: {ext}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _strip_bullet(line: str) -> Tuple[str, bool]:
    """Return (text_without_bullet, was_bullet)."""
    text = line
    for junk in BULLET_MOJIBAKE:
        if text.startswith(junk):
            text = text[len(junk):]
            return text.strip(), True
    stripped = text.lstrip()
    if stripped and stripped[0] in BULLET_CHARS:
        return stripped[1:].strip(), True
    if stripped.startswith("\uf0b7") or stripped.startswith("\uf0a7"):
        return stripped[1:].strip(), True
    return text.strip(), False


def _clean(line: str) -> str:
    """Collapse whitespace and strip stray bullet/pipe decoration."""
    text = line
    for junk in BULLET_MOJIBAKE:
        text = text.replace(junk, " ")
    text = re.sub(r"[\u2022\u25cf\u25aa\u25e6\u2023\u2043\u00b7\u25a0\u25a1\uf0b7]", " ", text)
    text = text.strip(" \t|*-\u2013\u2014")
    text = re.sub(r"^[\u2013\u2014]\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_date(raw: str, *, end: bool = False) -> Tuple[Optional[str], str]:
    """Normalize a date fragment to YYYY-MM / YYYY. Returns (value, confidence)."""
    text = (raw or "").strip()
    if not text:
        return None, "missing"
    if CURRENT_RE.search(text):
        return None, "current"
    for pattern in DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        year = int(match.group("y"))
        groups = match.groupdict()
        month_raw = groups.get("m")
        if month_raw and str(month_raw).isdigit():
            month = int(month_raw)
        else:
            month = MONTHS.get(str(groups.get("month", "")).lower())
        if month and 1 <= month <= 12:
            return f"{year:04d}-{month:02d}", "exact_month"
        return f"{year:04d}", "year_only"
    if re.fullmatch(r"(19|20)\d{2}", text):
        return text, "year_only"
    return None, "unparsed"


def _find_dates(line: str) -> List[Tuple[str, str]]:
    """All date fragments on a line, in order, as (raw, normalized).

    Matches are de-overlapped: a longer fragment (e.g. ISO ``2019-01-15``) wins
    over a shorter one contained inside it (``2019-01``), and a spurious
    ``2019-02`` inside ``01/2019-02/2022`` is dropped once ``01/2019`` is kept.
    """
    hits: List[Tuple[int, int, str]] = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(line):
            value, _confidence = normalize_date(match.group(0))
            if value:
                hits.append((match.start(), match.end(), value))
    if not hits:
        for match in YEAR_ONLY.finditer(line):
            hits.append((match.start(), match.end(), match.group(1)))
    hits.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    spans: List[Tuple[int, int]] = []
    values: List[str] = []
    for start, end, value in hits:
        if any(not (end <= kept_start or start >= kept_end) for kept_start, kept_end in spans):
            continue
        spans.append((start, end))
        if value not in values:
            values.append(value)
    return [(value, value) for value in values]


def _has_date_range(line: str) -> bool:
    if len(_find_dates(line)) >= 2:
        return True
    dates = _find_dates(line)
    if len(dates) == 1 and CURRENT_RE.search(line):
        return True
    return False


def _has_dateish(text: str) -> bool:
    """True when text contains anything a human would read as a date."""
    if not text:
        return False
    if re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text):
        return True
    if _MONTH_WORD.search(text):
        return True
    return bool(CURRENT_RE.search(text))


def _starts_with_action(line: str) -> bool:
    words = re.findall(r"[A-Za-z]+", line or "")
    if not words:
        return False
    first = words[0].lower()
    return first in _ACTION_WORDS or first.rstrip("ed") in _ACTION_WORDS


def _is_date_line(line: str) -> bool:
    """A short line whose only meaningful content is a date or date range.

    Used as header evidence for three-line layouts where the date sits on its
    own line. A responsibility sentence that merely contains a year is rejected
    because it either has a title word, a sentence verb, or too many words.
    """
    if not line or _title_score(line) > 0:
        return False
    if _looks_like_company(line):
        return False
    if not _has_dateish(line):
        return False
    if len(line.split()) > 6:
        return False
    return not _starts_with_action(line)


def _has_header_evidence(text: str) -> bool:
    """A real header separator or organisation suffix outside the date text."""
    if _starts_with_action(text):
        return False
    cleaned = _clean(text)
    for sep in _HEADER_SEPARATORS:
        if sep not in cleaned:
            continue
        parts = [part.strip() for part in cleaned.split(sep) if part.strip()]
        if len(parts) >= 2:
            return True
    return bool(_ORG_SUFFIX.search(_clean(_strip_date_fragments(text))))


def _is_header_fragment(line: str) -> bool:
    """A line that may be part of a multi-line header (not a responsibility)."""
    if not line or _find_dates(line):
        return False
    if _title_score(line) > 0:
        return True
    if _looks_like_company(line):
        return True
    return bool(LOCATION_HINT.search(line))


def _title_score(text: str) -> int:
    return len(TITLE_WORDS.findall(text or ""))


def _split_company_designation(line: str) -> Tuple[str, str]:
    """Split a header line into (company, designation) using title vocabulary."""
    text = line
    for pattern in DATE_PATTERNS:
        text = pattern.sub(" ", text)
    text = YEAR_ONLY.sub(" ", text)
    text = CURRENT_RE.sub(" ", text)
    text = re.sub(
        r"\b(?:to|till|until|from|since|through|present|current|now|date)\b",
        " ",
        text,
        flags=re.I,
    )
    text = _clean(text)

    for sep in (" | ", " - ", " \u2013 ", " \u2014 ", " \u2013", " \u2014", " at ", ", "):
        if sep in text:
            parts = [p.strip() for p in text.split(sep) if p.strip()]
            if len(parts) >= 2:
                left, right = parts[0], parts[1]
                # The side that reads like a job title is the designation.
                if _title_score(left) > _title_score(right):
                    return _clean(right), _clean(left)
                if _title_score(right) > _title_score(left):
                    return _clean(left), _clean(right)
                return _clean(left), _clean(right)
    return _clean(text), ""


def _looks_like_company(line: str) -> bool:
    """A company-ish line: org suffix, or capitalised words without a title.

    Organisation suffixes win over title vocabulary ("Senior Systems Pvt Ltd"),
    and location banners ("Bengaluru, India") are never companies.
    """
    if not line or len(line) > 90:
        return False
    if _find_dates(line):
        return False
    if LOCATION_HINT.search(line):
        return False
    if _ORG_SUFFIX.search(line):
        return True
    if _title_score(line) > 0:
        return False
    lowered = " " + line.lower() + " "
    if any(f" {word} " in lowered for word in _ACTION_WORDS):
        return False
    if line.rstrip().endswith("."):
        return False
    words = line.split()
    return 1 <= len(words) <= 6 and line[:1].isupper()


def _looks_like_job_header(line: str) -> bool:
    """Single-line header: a title plus dates, with header-shaped evidence.

    The evidence requirement stops a responsibility bullet that contains a year
    range ("Owned 2020-2022 roadmap as Senior Analyst") from becoming a fake
    employer. Unknown date spellings are still tolerated so an employer header
    is never dropped just because its date range looks unfamiliar.
    """
    if not line or len(line) > 180:
        return False
    if line.lstrip()[:1].isdigit():
        # A header always starts with a company or a title, never a bare date.
        return False
    if not _title_score(line):
        return False
    if _has_date_range(line):
        if _has_header_evidence(line):
            return True
        return not _starts_with_action(line)
    if _has_dateish(line) and _has_header_evidence(line):
        return True
    return False


def _extract_location(line: str) -> str:
    """Pull a location fragment out of a header/title line, if present."""
    cleaned = line
    for pattern in DATE_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)
    cleaned = YEAR_ONLY.sub(" ", cleaned)
    cleaned = CURRENT_RE.sub(" ", cleaned)
    for sep in (" | ", " - ", " \u2013 ", " \u2014 "):
        if sep in cleaned:
            parts = [p.strip() for p in cleaned.split(sep) if p.strip()]
            for part in reversed(parts):
                if LOCATION_HINT.search(part) and _title_score(part) == 0:
                    return _clean(part)
    # Comma-separated locations keep the city: "Bengaluru, India" is not "India".
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    for index in range(len(parts) - 1, -1, -1):
        part = parts[index]
        if not (LOCATION_HINT.search(part) and _title_score(part) == 0):
            continue
        if index > 0 and parts[index - 1] and not _title_score(parts[index - 1]):
            return _clean(f"{parts[index - 1]}, {part}")
        return _clean(part)
    return ""


def _classify_detail_line(line: str) -> str:
    low = line.lower()
    if re.match(r"^(technologies|tech stack|tools|environment|skills used)\s*[:\-]", low):
        return "technologies"
    if any(word in low for word in ACHIEVEMENT_WORDS):
        return "achievements"
    if any(word in low for word in PROJECT_WORDS):
        return "projects"
    return "responsibilities"


def _tech_hits(line: str, into: List[str]) -> None:
    for tech in _TECH_SORTED:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(tech) + r"(?![A-Za-z0-9])"
        if re.search(pattern, line, re.I) and tech not in into:
            into.append(tech)


def _new_entry() -> Dict[str, Any]:
    return {
        "company": "",
        "designation": "",
        "start_date": None,
        "end_date": None,
        "is_current": False,
        "date_confidence": "missing",
        "location": "",
        "responsibilities": [],
        "achievements": [],
        "technologies": [],
        "projects": [],
        "metrics": [],
    }


def _finalize_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    # Keep project-classified details once: move them into responsibilities
    # rather than duplicating the same bullet in both fields.
    if not entry["responsibilities"] and entry["projects"]:
        entry["responsibilities"] = list(entry["projects"])
        entry["projects"] = []
    # A single unbounded past date cannot be both start and end: never invent.
    if entry["start_date"] and entry["end_date"] and entry["start_date"] > entry["end_date"]:
        entry["start_date"], entry["end_date"] = entry["end_date"], entry["start_date"]
    return entry


# ---------------------------------------------------------------------------
# Employment parsing (block based)
# ---------------------------------------------------------------------------
def parse_employment(lines: List[str]) -> Dict[str, Any]:
    """Split an experience section into per-employer entries.

    A header may occupy up to three consecutive non-bullet lines; the parser
    collects a small window, decides where the (company, designation, dates)
    triple lives, and only then opens a new entry. Everything else attaches to
    the entry currently open.
    """
    entries: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    pending: List[str] = []          # header candidate lines for the next entry
    orphan_bullets: List[str] = []   # bullets seen before the first header

    def flush_pending_into_current() -> None:
        """Pending lines belonged to the open entry as detail, not a new header."""
        nonlocal pending
        if current is None:
            pending = []
            return
        for raw in pending:
            _append_detail(current, raw)
        pending = []

    def open_entry(header_lines: List[str]) -> None:
        nonlocal current
        entry = _new_entry()
        text_pool = " ".join(header_lines)
        dates = _find_dates(text_pool)
        if dates:
            entry["start_date"] = dates[0][0]
            if len(dates) >= 2:
                entry["end_date"] = dates[1][0]
            if any(len(value) == 4 for value in (dates[0][0], dates[1][0] if len(dates) >= 2 else "")):
                entry["date_confidence"] = "year_only"
            else:
                entry["date_confidence"] = "exact_month" if len(dates) >= 2 else "partial"
        if CURRENT_RE.search(text_pool):
            entry["is_current"] = True
            entry["end_date"] = None
            entry["date_confidence"] = "current" if not dates else entry["date_confidence"]

        # Work out designation/company from the header lines. Organisation-shaped
        # lines are never candidates for the "title" slot ("Senior Systems Pvt
        # Ltd" must stay a company even though it contains a title word).
        best_title_line, best_title_score = "", 0
        for raw in header_lines:
            is_combined_header = any(
                sep in raw for sep in (" | ", " - ", " \u2013 ", " \u2014 ")
            )
            if _looks_like_company(raw) and not is_combined_header:
                continue
            score = _title_score(raw)
            if score > best_title_score:
                best_title_line, best_title_score = raw, score

        candidates = [
            _clean(_strip_date_fragments(raw))
            for raw in header_lines
        ]
        candidates = [c for c in candidates if c and c != best_title_line]
        if best_title_line:
            stripped_title = _clean(_strip_date_fragments(best_title_line))
            # A title line may still carry "Title | Company" — split it.
            company_from_title, designation = _split_company_designation(best_title_line)
            if designation:
                entry["designation"] = designation
                if _looks_like_company(company_from_title):
                    entry["company"] = company_from_title
            else:
                entry["designation"] = stripped_title
        for cand in candidates:
            if not entry["company"] and _looks_like_company(cand):
                entry["company"] = cand
                continue
            if not entry["designation"] and not LOCATION_HINT.search(cand):
                entry["designation"] = cand
        if not entry["designation"] and len(candidates) >= 1 and not entry["company"]:
            entry["company"] = candidates[0]

        # Fallback: one-line "Company - Title" style headers.
        if not entry["company"] and not entry["designation"] and header_lines:
            company, designation = _split_company_designation(header_lines[0])
            entry["company"], entry["designation"] = company, designation

        location = ""
        for raw in header_lines:
            location = location or _extract_location(raw)
        entry["location"] = location

        # Bullets written before the first recognised header belong to the first
        # employable entry we can open (never discard user content).
        if orphan_bullets:
            for raw in orphan_bullets:
                _append_detail(entry, raw)
            orphan_bullets.clear()

        current = entry
        entries.append(entry)

    def _append_detail(entry: Dict[str, Any], raw: str) -> None:
        text, _ = _strip_bullet(raw)
        line = _clean(text)
        if not line:
            return
        # A banner line that is just a place name belongs to the entry header,
        # not to its responsibilities.
        if (
            not entry["location"]
            and len(line) <= 60
            and LOCATION_HINT.search(line)
            and not _title_score(line)
            and not _find_dates(line)
            and len(line.split()) <= 5
        ):
            entry["location"] = line
            return
        bucket = _classify_detail_line(line)
        if line not in entry[bucket]:
            entry[bucket].append(line)
        _tech_hits(line, entry["technologies"])
        for metric in METRIC_RE.findall(line):
            metric = metric.strip()
            if metric and metric not in entry["metrics"]:
                entry["metrics"].append(metric)
        if bucket == "technologies":
            tail = line.split(":", 1)[-1] if ":" in line else line
            for tech in _split_skills(tail):
                if tech and tech not in entry["technologies"]:
                    entry["technologies"].append(tech)

    for raw in lines:
        line = _clean(raw)
        if not line:
            continue
        text, is_bullet = _strip_bullet(raw)
        body = _clean(text)
        if is_bullet:
            if current is not None:
                if pending:
                    flush_pending_into_current()
                _append_detail(current, raw)
            else:
                orphan_bullets.append(raw)
            continue

        # Non-bullet line: try to grow a header window.
        pending.append(body)
        window = pending[-3:]
        window_text = " ".join(window)
        confident_single = _looks_like_job_header(body)
        window_has_dates = _has_date_range(window_text) or any(
            _is_date_line(item) for item in window
        )
        window_has_evidence = any(
            _looks_like_company(item)
            or _is_date_line(item)
            or _looks_like_job_header(item)
            for item in window
        )
        confident_window = (
            len(window) >= 2
            and window_has_dates
            and any(_title_score(item) > 0 for item in window)
            and window_has_evidence
        )
        if confident_single or confident_window:
            if confident_single:
                # Only keep buffered lines that can be part of the header
                # (company/location/title); everything else is detail for the
                # previous employer.
                prior = pending[:-1]
                join_window = bool(prior) and all(
                    _is_header_fragment(item) for item in prior
                )
                use = list(pending) if join_window else [body]
            else:
                use = window
            # Lines that were buffered before the header window are detail for
            # the previous employer, not disposable.
            leftovers = pending[: len(pending) - len(use)]
            if leftovers and current is not None:
                for old in leftovers:
                    _append_detail(current, old)
            if current is not None:
                # If the open entry already has a header, finalize it.
                entries[-1] = _finalize_entry(entries[-1])
            pending = []
            open_entry(use)
            continue

        if len(pending) > 3:
            # Too long for a header window; treat the oldest line as detail.
            oldest = pending.pop(0)
            if current is not None:
                _append_detail(current, oldest)
            else:
                pending = pending[-2:]

    if pending:
        if current is not None:
            flush_pending_into_current()
        else:
            for raw in pending:
                if _title_score(raw) or "/" in raw or "|" in raw:
                    open_entry([raw])
    if entries:
        entries[-1] = _finalize_entry(entries[-1])
    return {"experience": [e for e in entries if e["company"] or e["designation"]]}


def _strip_date_fragments(text: str) -> str:
    out = text
    for pattern in DATE_PATTERNS:
        out = pattern.sub(" ", out)
    out = YEAR_ONLY.sub(" ", out)
    out = re.sub(
        r"\b(?:to|till|until|from|since|through|present|current|now|date|--)\b",
        " ",
        out,
        flags=re.I,
    )
    return out


# ---------------------------------------------------------------------------
# Experience duration
# ---------------------------------------------------------------------------
def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month) + 1


def _ym_to_date(value: str, *, end_of_month: bool = False) -> Optional[date]:
    """Parse ``YYYY`` / ``YYYY-MM`` (and tolerate ``YYYY-MM-DD``) to a date.

    Invalid input returns ``None``; it must never raise ``ValueError`` (the
    manual-correction endpoint accepts four-digit strings such as ``"0000"``).
    """
    if not value:
        return None
    parts = str(value).split("-")
    try:
        year = int(parts[0])
    except (TypeError, ValueError):
        return None
    if not 1 <= year <= 9999:
        return None
    has_month = len(parts) > 1 and parts[1].isdigit()
    month = int(parts[1]) if has_month else (12 if end_of_month else 1)
    if not 1 <= month <= 12:
        month = 12 if end_of_month else 1
    try:
        if end_of_month:
            if month == 12:
                return date(year, 12, 31)
            next_month = date(year, month + 1, 1)
            return date.fromordinal(next_month.toordinal() - 1)
        return date(year, month, 1)
    except ValueError:
        return None


def compute_total_experience(
    entries: List[Dict[str, Any]], *, as_of: Optional[str] = None
) -> Dict[str, Any]:
    """Compute non-overlapping employment months and a human summary.

    Overlapping intervals are merged so concurrent roles are never double
    counted. Missing dates are reported as uncertain rather than guessed.
    Entries that are not mappings (legacy ``list[str]`` rows) are skipped and
    flagged as uncertain instead of raising AttributeError.
    """
    today = date.today()
    end_default = (_ym_to_date(as_of, end_of_month=True) if as_of else None) or today
    intervals: List[Tuple[date, date]] = []
    uncertain = False
    missing_dates = 0
    for entry in entries or []:
        if not isinstance(entry, dict):
            uncertain = True
            missing_dates += 1
            continue
        start = _ym_to_date(entry.get("start_date"))
        if not start:
            uncertain = True
            missing_dates += 1
            continue
        if entry.get("is_current"):
            end = end_default
        else:
            end = _ym_to_date(entry.get("end_date"), end_of_month=True)
        if not end:
            uncertain = True
            missing_dates += 1
            continue
        if end < start:
            uncertain = True
            continue
        intervals.append((start, end))
    if not intervals:
        return {
            "total_months": 0,
            "total_years": 0,
            "summary": "Unknown",
            "uncertain": True,
            "intervals": 0,
            "entries_counted": 0,
            "entries_missing_dates": missing_dates,
            "calculation": "No employment entry had both a start and an end date.",
        }
    intervals.sort()
    merged: List[Tuple[date, date]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    months = sum(_months_between(start, end) for start, end in merged)
    years = months // 12
    rem = months % 12
    parts = []
    if years:
        parts.append(f"{years} year{'s' if years != 1 else ''}")
    if rem:
        parts.append(f"{rem} month{'s' if rem != 1 else ''}")
    return {
        "total_months": months,
        "total_years": years,
        "summary": " ".join(parts) or "< 1 month",
        "uncertain": uncertain,
        "intervals": len(merged),
        "entries_counted": len(intervals),
        "entries_missing_dates": missing_dates,
        "calculation": (
            "Sum of non-overlapping month ranges across "
            f"{len(intervals)} dated role(s), merged into {len(merged)} interval(s)."
        ),
    }


# ---------------------------------------------------------------------------
# Whole-resume parsing
# ---------------------------------------------------------------------------
def parse_education(lines: List[str]) -> List[Dict[str, Any]]:
    """Parse education entries, keeping one degree per row.

    A date-only line ("2012 - 2016") attaches to the degree above it instead of
    becoming its own education row, and a bullet note ("First class with
    distinction") is never stored as a school.
    """
    entries: List[Dict[str, Any]] = []
    pending_dates: List[str] = []
    for raw in lines:
        line = _clean(raw)
        if not line:
            continue
        body, is_bullet = _strip_bullet(raw)
        body_clean = _clean(body)
        if is_bullet and not _EDUCATION_DEGREE.search(body_clean) and not _find_dates(body_clean):
            # A bullet note under a degree is not itself an education entry.
            continue
        dates = _find_dates(line)
        text_source = body if is_bullet else line
        text = _clean(_strip_date_fragments(text_source))
        text = text.strip(" -|,\u00b7\u2013\u2014")
        if not text:
            if dates:
                if entries and not entries[-1]["start_date"]:
                    entries[-1]["start_date"] = dates[0][0]
                    if len(dates) > 1:
                        entries[-1]["end_date"] = dates[-1][0]
                elif (
                    entries
                    and entries[-1]["start_date"]
                    and not entries[-1]["end_date"]
                    and len(dates) > 1
                ):
                    entries[-1]["end_date"] = dates[-1][0]
                else:
                    pending_dates = [value for value, _ in dates[:2]]
            continue
        school, degree = "", ""
        if " | " in text:
            left, right = text.split(" | ", 1)
            school, degree = _clean(left), _clean(right)
        elif " - " in text:
            left, right = text.split(" - ", 1)
            school, degree = _clean(left), _clean(right)
        elif "," in text:
            left, right = text.split(",", 1)
            if _EDUCATION_DEGREE.search(left) and not _EDUCATION_DEGREE.search(right):
                school, degree = _clean(right), _clean(left)
            else:
                school, degree = _clean(left), _clean(right)
        else:
            if _EDUCATION_DEGREE.search(text):
                degree = text
            else:
                school = text
        # If one side actually holds the degree, swap into the right slots.
        if school and _EDUCATION_DEGREE.search(school) and not _EDUCATION_DEGREE.search(degree):
            school, degree = degree, school

        start = None
        end = None
        if dates:
            start = dates[0][0]
            end = dates[-1][0] if len(dates) > 1 else None
            pending_dates = []
        elif pending_dates:
            start = pending_dates[0]
            end = pending_dates[1] if len(pending_dates) > 1 else None
            pending_dates = []
        entries.append(
            {
                "school": school,
                "degree": degree,
                "field_of_study": "",
                "start_date": start,
                "end_date": end,
            }
        )
    return entries


def parse_resume_text(text: str) -> Dict[str, Any]:
    """Parse raw resume text into structured sections."""
    raw_lines = [ln for ln in text.splitlines()]
    lines = [ln.strip() for ln in raw_lines if ln.strip()]
    sections: Dict[str, Any] = {
        "full_name": "",
        "email": "",
        "phone": "",
        "location": "",
        "linkedin_url": "",
        "portfolio_url": "",
        "headline": "",
        "summary": "",
        "skills": [],
        "experience": [],
        "education": [],
        "certifications": [],
        "projects": [],
        "awards": [],
        "languages": [],
        "publications": [],
    }
    buckets: Dict[str, List[str]] = {}
    current_section: Optional[str] = None
    header_index = 0

    for raw_line in lines:
        sec, inline = _match_heading(raw_line)
        if sec is not None:
            current_section = sec
            buckets.setdefault(sec, [])
            if inline:
                buckets[sec].append(inline)
            continue
        if current_section is None:
            if not sections["email"]:
                match = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw_line)
                if match:
                    sections["email"] = match.group(0)
            if not sections["phone"]:
                match = re.search(r"[+]?[\d][\d\s\-().]{6,20}", raw_line)
                if match and len(re.sub(r"\D", "", match.group(0))) >= 7:
                    sections["phone"] = match.group(0).strip()
            if not sections["linkedin_url"]:
                match = re.search(
                    r"(?:https?://)?(?:www\.)?linkedin\.com/[\w\-./%]+\S*", raw_line, re.I
                )
                if match:
                    sections["linkedin_url"] = match.group(0)
            if not sections["portfolio_url"]:
                match = re.search(r"https?://\S+", raw_line, re.I)
                if match and "linkedin.com" not in match.group(0).lower():
                    sections["portfolio_url"] = match.group(0).rstrip(".,)")
            has_contact = any(
                token in raw_line for token in ("@", "http", "www.")
            ) or re.search(r"\d{3}[\s-]\d{3}[\s-]\d{4}", raw_line)
            if header_index == 0 and not has_contact and not sections["full_name"]:
                candidate = _clean(raw_line)
                if candidate and not _title_score(candidate):
                    sections["full_name"] = candidate
                elif candidate:
                    sections["full_name"] = candidate
            elif (
                header_index >= 1
                and not has_contact
                and not sections["headline"]
                and not _find_dates(raw_line)
                and not LOCATION_HINT.search(raw_line)
            ):
                # The line under the name is conventionally the headline; keep
                # it verbatim rather than guessing a title from vocabulary.
                sections["headline"] = _clean(raw_line)
            if not sections["location"] and LOCATION_HINT.search(raw_line) and _title_score(raw_line):
                sections["location"] = _extract_location(raw_line)
            header_index += 1
            continue
        buckets.setdefault(current_section, []).append(raw_line)

    if buckets.get("summary"):
        sections["summary"] = " ".join(_clean(line) for line in buckets["summary"]).strip()
    if buckets.get("skills"):
        sections["skills"] = _split_skills("\n".join(buckets["skills"]))
    for simple in ("certifications", "projects", "awards", "languages", "publications"):
        if buckets.get(simple):
            items = []
            for line in buckets[simple]:
                body, _ = _strip_bullet(line)
                cleaned = _clean(body)
                if cleaned:
                    items.append(cleaned)
            sections[simple] = items
    if buckets.get("education"):
        sections["education"] = parse_education(buckets["education"])

    exp_lines = buckets.get("experience") or []
    if exp_lines:
        parsed_exp = parse_employment(exp_lines)["experience"]
        sections["experience"] = parsed_exp
        if not sections["headline"] and parsed_exp:
            current_roles = [e for e in parsed_exp if e.get("is_current")]
            best = current_roles[0] if current_roles else parsed_exp[0]
            if best.get("designation"):
                sections["headline"] = best["designation"]
    if not sections["location"]:
        for entry in sections["experience"]:
            if entry.get("location"):
                sections["location"] = entry["location"]
                break
    sections["total_experience"] = compute_total_experience(sections["experience"])
    return sections


def parse_resume_bytes_v2(data: bytes, file_type: str) -> dict:
    text = extract_text(data, file_type)
    parsed = parse_resume_text(text)
    parsed["extraction_method"] = "heuristic_v2"
    parsed["raw_word_count"] = len(re.findall(r"\S+", text))
    return parsed
