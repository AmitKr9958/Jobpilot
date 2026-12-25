"""Live, free job-source adapters.

Only public endpoints with an explicit API are used.  No source is scraped, no
CAPTCHA/auth wall is bypassed, and records always retain their original URL and
source attribution.  A provider that is missing credentials reports itself as
unavailable rather than returning invented jobs.

Sources
-------
* Arbeitnow  https://www.arbeitnow.com/api  (public, Europe-heavy)
* Remotive   https://remotive.com/api/remote-jobs  (public, remote roles)
* Adzuna     https://developer.adzuna.com/  (free developer key required,
  India country code ``in``)
* Himalayas  https://himalayas.app/jobs/api  (public remote-job API, paged)
* Greenhouse / Lever / Ashby public posting APIs (by company board token)
"""

from __future__ import annotations

import asyncio
import html
import os
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit

import httpx

USER_AGENT = "JobPilotPro/1.0 (+https://github.com/AmitKr9958/Job-auto-fill)"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"
GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
LEVER_URL = "https://api.lever.co/v0/postings/{board}"
ASHBY_URL = "https://api.ashbyhq.com/posting-api/job-board/{board}"
HIMALAYAS_URL = "https://himalayas.app/jobs/api/search"
HIMALAYAS_HOST = "himalayas.app"
_BOARD_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def _safe_http_url(raw: Any) -> str:
    value = str(raw or "").strip()
    if not value or len(value) > 2048:
        return ""
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return value


def _safe_himalayas_url(raw: Any) -> str:
    """Only accept HTTPS links on Himalayas (the provider we queried)."""
    value = _safe_http_url(raw)
    if not value:
        return ""
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme.lower() != "https" or not (
        host == HIMALAYAS_HOST or host.endswith("." + HIMALAYAS_HOST)
    ):
        return ""
    return value


class JobSourceError(RuntimeError):
    """A source could not be reached or returned an unusable payload."""


class SourceNotConfigured(JobSourceError):
    """The source requires credentials that are not present."""


@dataclass(frozen=True)
class SourceJob:
    source: str
    extern_id: str
    title: str
    company_name: str
    url: str
    location: str = ""
    remote_allowed: bool = False
    employment_type: Optional[str] = None
    salary_range: Optional[str] = None
    job_description: Optional[str] = None
    posted_date: Optional[date] = None
    expires_date: Optional[date] = None
    seniority: Optional[str] = None
    source_name: str = ""
    attribution_url: str = ""

    def as_job_create(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "extern_id": self.extern_id,
            "title": self.title,
            "company_name": self.company_name,
            "url": self.url,
            "location": self.location or None,
            "remote_allowed": self.remote_allowed,
            "employment_type": self.employment_type,
            "salary_range": self.salary_range,
            "job_description": self.job_description,
            "posted_date": self.posted_date.isoformat() if self.posted_date else None,
            "expires_date": self.expires_date.isoformat() if self.expires_date else None,
            "seniority": self.seniority,
            "job_status": "active",
        }


def _text(value: Any) -> str:
    if value is None:
        return ""
    value = html.unescape(_TAG_RE.sub(" ", str(value)))
    return _SPACE_RE.sub(" ", value).strip()


def _clip(value: Any, limit: int = 20_000) -> str:
    return _text(value)[:limit]


TITLE_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(value: Any) -> list[str]:
    text = str(value or "").lower()
    # Treat the common unhyphenated product spelling as the same two tokens
    # as "Power BI" so server-side abbreviations do not disappear.
    text = re.sub(r"\bpowerbi\b", "power bi", text)
    return TITLE_TOKEN_RE.findall(text)


def _title_relevant(title: str, company: str, keywords: str) -> bool:
    """A text hit in a description is not enough to call a role a keyword match.

    For example, "Power BI" must not match a Finance Manager just because a
    billing description happens to contain the letters "bi" inside "billing".
    That case was previously admitted by substring matching.  We now require
    whole tokens and at least one query token (or its BI equivalent) in the
    title, while still allowing a company-name lookup.
    """
    query_tokens = _tokens(keywords)
    if not query_tokens:
        return True
    company_tokens = set(_tokens(company))
    if all(token in company_tokens for token in query_tokens):
        return True
    title_tokens = set(_tokens(title))
    if "bi" in title_tokens:
        title_tokens.update({"business", "intelligence"})
    if {"business", "intelligence"} <= title_tokens:
        title_tokens.add("bi")
    if any(token in title_tokens for token in query_tokens):
        return True
    # A Power BI/BI search should keep analytics-architect titles even though
    # the product name is in the description rather than the title.
    return "bi" in query_tokens and "analytics" in title_tokens


def _matches(job: SourceJob, keywords: str, location: str) -> bool:
    title = job.title or ""
    company = job.company_name or ""
    description = job.job_description or ""
    location_text = job.location or ""
    haystack_tokens = set(
        _tokens(" ".join([title, company, description, location_text]))
    )
    if keywords:
        terms = _tokens(keywords)
        if terms and not all(term in haystack_tokens for term in terms):
            return False
        if not _title_relevant(title, company, keywords):
            return False
    if location and location.lower() not in job.location.lower():
        # Remote roles do not carry an Indian city; a location filter should
        # still be able to find them when the user searches for "remote".
        if "remote" not in location.lower() or not job.remote_allowed:
            return False
    return True


async def fetch_arbeitnow(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
) -> list[SourceJob]:
    """Fetch the public Arbeitnow feed (one page, newest first)."""
    response = await client.get(ARBEITNOW_URL, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise JobSourceError("Arbeitnow returned an unexpected payload")

    jobs: list[SourceJob] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or "").strip()
        url = _safe_http_url(row.get("url"))
        title = _text(row.get("title"))
        company = _text(row.get("company_name"))
        if not (slug and url and title and company):
            continue
        created = row.get("created_at")
        posted: Optional[date] = None
        if isinstance(created, (int, float)):
            try:
                posted = datetime.fromtimestamp(created, tz=timezone.utc).date()
            except (OverflowError, OSError, ValueError):
                posted = None
        job_types = row.get("job_types") or []
        job = SourceJob(
            source="arbeitnow",
            extern_id=slug,
            title=title[:512],
            company_name=company[:255],
            url=url,
            location=_text(row.get("location"))[:512],
            remote_allowed=bool(row.get("remote")),
            employment_type=", ".join(_text(x) for x in job_types if x)[:128] or None,
            job_description=_clip(row.get("description")),
            posted_date=posted,
            source_name="Arbeitnow",
            attribution_url="https://www.arbeitnow.com/",
        )
        if _matches(job, keywords, location):
            jobs.append(job)
        if len(jobs) >= limit:
            break
    return jobs


async def fetch_remotive(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
) -> list[SourceJob]:
    """Fetch public remote jobs from Remotive."""
    params: dict[str, Any] = {"limit": min(limit, 100)}
    if keywords:
        params["search"] = keywords
    response = await client.get(
        REMOTIVE_URL, params=params, headers={"User-Agent": USER_AGENT}
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise JobSourceError("Remotive returned an unexpected payload")

    jobs: list[SourceJob] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        job_id = row.get("id")
        url = _safe_http_url(row.get("url"))
        title = _text(row.get("title"))
        company = _text(row.get("company_name"))
        if not (job_id and url and title and company):
            continue
        posted: Optional[date] = None
        raw_date = row.get("publication_date")
        if isinstance(raw_date, str):
            try:
                posted = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
            except ValueError:
                posted = None
        tags = row.get("tags") or []
        description = _clip(row.get("description"))
        if tags:
            description = f"{description}\nTags: {', '.join(map(str, tags))}"[:20_000]
        remote_location = _text(row.get("candidate_required_location"))
        job = SourceJob(
            source="remotive",
            extern_id=str(job_id),
            title=title[:512],
            company_name=company[:255],
            url=url,
            location=remote_location or "Remote",
            remote_allowed=True,
            employment_type=_text(row.get("job_type"))[:128] or None,
            salary_range=_text(row.get("salary"))[:255] or None,
            job_description=description,
            posted_date=posted,
            source_name="Remotive",
            attribution_url="https://remotive.com/",
        )
        if _matches(job, keywords, location):
            jobs.append(job)
        if len(jobs) >= limit:
            break
    return jobs


def _adzuna_credentials() -> tuple[str, str]:
    app_id = os.environ.get("ADZUNA_APP_ID", "").strip()
    app_key = os.environ.get("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key:
        raise SourceNotConfigured(
            "Adzuna requires ADZUNA_APP_ID and ADZUNA_APP_KEY (free developer account)"
        )
    return app_id, app_key


async def fetch_adzuna(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    country: str = "in",
    limit: int = 50,
) -> list[SourceJob]:
    """Fetch Adzuna results for India (or another configured country)."""
    app_id, app_key = _adzuna_credentials()
    country = (country or "in").lower()
    if not re.fullmatch(r"[a-z]{2}", country):
        raise JobSourceError("Invalid Adzuna country code")
    params = {
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": min(limit, 50),
        "what": keywords or None,
        "where": location or None,
        "content-type": "application/json",
    }
    response = await client.get(
        ADZUNA_URL.format(country=country),
        params={k: v for k, v in params.items() if v is not None},
        headers={"User-Agent": USER_AGENT},
    )
    if response.status_code in {401, 403}:
        raise SourceNotConfigured("Adzuna rejected the configured credentials")
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise JobSourceError("Adzuna returned an unexpected payload")

    jobs: list[SourceJob] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        job_id = row.get("id")
        url = _safe_http_url(row.get("redirect_url"))
        title = _text(row.get("title"))
        company = _text((row.get("company") or {}).get("display_name"))
        if not (job_id and url and title and company):
            continue
        posted: Optional[date] = None
        raw_date = row.get("created")
        if isinstance(raw_date, str):
            try:
                posted = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date()
            except ValueError:
                posted = None
        location_name = _text((row.get("location") or {}).get("display_name"))
        salary_min = row.get("salary_min")
        salary_max = row.get("salary_max")
        salary = None
        if salary_min or salary_max:
            salary = f"{salary_min or '?'} - {salary_max or '?'} INR"
        job = SourceJob(
            source="adzuna",
            extern_id=str(job_id),
            title=title[:512],
            company_name=company[:255],
            url=url,
            location=location_name[:512],
            remote_allowed="remote" in (location_name or "").lower(),
            employment_type=_text(row.get("contract_time"))[:128] or None,
            salary_range=salary,
            job_description=_clip(row.get("description")),
            posted_date=posted,
            source_name="Adzuna",
            attribution_url="https://www.adzuna.com/",
        )
        if _matches(job, keywords, location):
            jobs.append(job)
        if len(jobs) >= limit:
            break
    return jobs


def _parse_board_slugs(provider: str, explicit_slug: Optional[str] = None) -> list[str]:
    env_key = f"JOB_BOARD_{provider.upper()}_SLUGS"
    raw = explicit_slug or os.environ.get(env_key, "")
    slugs: list[str] = []
    for item in raw.split(","):
        token = item.strip()
        if not token:
            continue
        if not _BOARD_SLUG_RE.fullmatch(token):
            raise JobSourceError(f"Invalid {provider} board slug")
        slugs.append(token)
    if not slugs:
        raise SourceNotConfigured(
            f"Pass board token as '{provider}:<company_slug>' or configure {env_key}"
        )
    return slugs[:5]


async def fetch_greenhouse(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
    board_slug: Optional[str] = None,
) -> list[SourceJob]:
    """Fetch public jobs from official Greenhouse Boards JSON API (boards-api.greenhouse.io)."""
    slugs = _parse_board_slugs("greenhouse", board_slug)
    jobs: list[SourceJob] = []
    for slug in slugs:
        response = await client.get(
            GREENHOUSE_URL.format(board=slug),
            params={"content": "true"},
            headers={"User-Agent": USER_AGENT},
        )
        if response.status_code == 404:
            continue
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = _safe_http_url(row.get("absolute_url"))
            title = _text(row.get("title"))
            loc_name = _text((row.get("location") or {}).get("name"))
            if not (url and title):
                continue
            posted: Optional[date] = None
            raw_dt = row.get("updated_at")
            if isinstance(raw_dt, str):
                try:
                    posted = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).date()
                except ValueError:
                    posted = None
            job = SourceJob(
                source=f"greenhouse:{slug}",
                extern_id=str(row.get("id") or url),
                title=title[:512],
                company_name=_text(row.get("company_name") or slug)[:255],
                url=url,
                location=loc_name[:512],
                remote_allowed="remote" in loc_name.lower(),
                job_description=_clip(row.get("content")),
                posted_date=posted,
                source_name="Greenhouse Board API",
                attribution_url=f"https://boards.greenhouse.io/{slug}",
            )
            if _matches(job, keywords, location):
                jobs.append(job)
            if len(jobs) >= limit:
                return jobs
    return jobs


async def fetch_lever(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
    board_slug: Optional[str] = None,
) -> list[SourceJob]:
    """Fetch public jobs from official Lever Postings JSON API (api.lever.co)."""
    slugs = _parse_board_slugs("lever", board_slug)
    jobs: list[SourceJob] = []
    for slug in slugs:
        response = await client.get(
            LEVER_URL.format(board=slug),
            params={"mode": "json"},
            headers={"User-Agent": USER_AGENT},
        )
        if response.status_code == 404:
            continue
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = _safe_http_url(row.get("hostedUrl"))
            title = _text(row.get("text"))
            cats = row.get("categories") or {}
            loc_name = _text(cats.get("location"))
            if not (url and title):
                continue
            posted: Optional[date] = None
            created_ms = row.get("createdAt")
            if isinstance(created_ms, (int, float)):
                try:
                    posted = datetime.fromtimestamp(created_ms / 1000.0, tz=timezone.utc).date()
                except (OverflowError, OSError, ValueError):
                    posted = None
            desc = _clip(row.get("descriptionPlain") or row.get("description"))
            job = SourceJob(
                source=f"lever:{slug}",
                extern_id=str(row.get("id") or url),
                title=title[:512],
                company_name=slug[:255],
                url=url,
                location=loc_name[:512],
                remote_allowed="remote" in loc_name.lower() or str(row.get("workplaceType") or "").lower() == "remote",
                employment_type=_text(cats.get("commitment"))[:128] or None,
                job_description=desc,
                posted_date=posted,
                source_name="Lever Postings API",
                attribution_url=f"https://jobs.lever.co/{slug}",
            )
            if _matches(job, keywords, location):
                jobs.append(job)
            if len(jobs) >= limit:
                return jobs
    return jobs


async def fetch_ashby(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
    board_slug: Optional[str] = None,
) -> list[SourceJob]:
    """Fetch public jobs from official Ashby Posting JSON API (api.ashbyhq.com)."""
    slugs = _parse_board_slugs("ashby", board_slug)
    jobs: list[SourceJob] = []
    for slug in slugs:
        response = await client.get(
            ASHBY_URL.format(board=slug),
            headers={"User-Agent": USER_AGENT},
        )
        if response.status_code == 404:
            continue
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = _safe_http_url(row.get("jobUrl") or row.get("applyUrl"))
            title = _text(row.get("title"))
            loc_name = _text(row.get("location"))
            if not (url and title):
                continue
            posted: Optional[date] = None
            raw_dt = row.get("publishedAt")
            if isinstance(raw_dt, str):
                try:
                    posted = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).date()
                except ValueError:
                    posted = None
            job = SourceJob(
                source=f"ashby:{slug}",
                extern_id=str(row.get("id") or url),
                title=title[:512],
                company_name=slug[:255],
                url=url,
                location=loc_name[:512],
                remote_allowed=bool(row.get("isRemote")) or "remote" in loc_name.lower(),
                employment_type=_text(row.get("employmentType"))[:128] or None,
                job_description=_clip(row.get("descriptionPlain") or row.get("descriptionHtml")),
                posted_date=posted,
                source_name="Ashby Posting API",
                attribution_url=f"https://jobs.ashbyhq.com/{slug}",
            )
            if _matches(job, keywords, location):
                jobs.append(job)
            if len(jobs) >= limit:
                return jobs
    return jobs


def _himalayas_date(value: Any) -> Optional[date]:
    """Himalayas publishes Unix timestamps; tolerate strings and milliseconds."""
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            value = float(cleaned)
        except ValueError:
            try:
                return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).date()
            except ValueError:
                return None
    if not isinstance(value, (int, float)):
        return None
    seconds = float(value)
    if seconds > 1_000_000_000_000:
        seconds /= 1000.0
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


def _himalayas_salary(row: dict[str, Any]) -> Optional[str]:
    low = row.get("minSalary")
    high = row.get("maxSalary")
    if low is None and high is None:
        return None

    def number(value: Any) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(int(value)) if float(value).is_integer() else str(value)
        return "?"

    value = f"{number(low)} - {number(high)}"
    currency = _text(row.get("currency"))
    period = _text(row.get("salaryPeriod"))
    if currency:
        value += f" {currency}"
    if period:
        value += f" {period}"
    return value[:255]


_INDIA_LOCATION_HINTS = {
    "delhi",
    "new delhi",
    "delhi ncr",
    "gurgaon",
    "gurugram",
    "noida",
    "faridabad",
    "pune",
    "hyderabad",
    "mumbai",
    "bengaluru",
    "bangalore",
    "chennai",
    "kolkata",
    "ahmedabad",
    "india",
}
_HIMALAYAS_COUNTRIES = {
    "india": "India",
    "united states": "United States",
    "usa": "United States",
    "canada": "Canada",
    "united kingdom": "United Kingdom",
    "germany": "Germany",
    "france": "France",
    "spain": "Spain",
    "poland": "Poland",
    "czechia": "Czechia",
    "brazil": "Brazil",
    "mexico": "Mexico",
    "netherlands": "Netherlands",
    "singapore": "Singapore",
    "japan": "Japan",
    "australia": "Australia",
    "romania": "Romania",
    "hungary": "Hungary",
    "slovakia": "Slovakia",
}


def _himalayas_country(location: str) -> Optional[str]:
    """Translate a location filter that is a known country/Indian city.

    Himalayas only exposes country restrictions, not cities.  Sending a city
    such as "Pune" as its ``country`` parameter returns nothing, so map known
    Indian city names to India for server-side narrowing and let ``_matches``
    continue to apply the user's literal location filter.
    """
    normalized = _SPACE_RE.sub(" ", _text(location).lower()).strip()
    if not normalized:
        return None
    if normalized in _HIMALAYAS_COUNTRIES:
        return _HIMALAYAS_COUNTRIES[normalized]
    if any(hint in normalized for hint in _INDIA_LOCATION_HINTS):
        return "India"
    return None


async def fetch_himalayas(
    client: httpx.AsyncClient,
    *,
    keywords: str = "",
    location: str = "",
    limit: int = 50,
) -> list[SourceJob]:
    """Fetch public remote jobs from the Himalayas search API.

    The API's own search is deliberately fuzzy.  We page a bounded number of
    result pages and still run the shared exact-term filter over every row, so
    a broad server hit never bypasses JobPilot's filter semantics.
    """
    jobs: list[SourceJob] = []
    # Five pages = 100 raw records.  This is enough for a useful free refresh
    # without turning a single search into an unbounded crawler.
    for page in range(1, 6):
        params: dict[str, Any] = {"sort": "recent", "page": page}
        if keywords:
            params["q"] = keywords
        country = _himalayas_country(location)
        if country:
            params["country"] = country
        response = await client.get(
            HIMALAYAS_URL, params=params, headers={"User-Agent": USER_AGENT}
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise JobSourceError("Himalayas returned an unexpected payload")
        if not rows:
            break

        for row in rows:
            if not isinstance(row, dict):
                continue
            title = _text(row.get("title"))
            company = _text(row.get("companyName"))
            canonical = _safe_himalayas_url(row.get("guid"))
            url = canonical or _safe_himalayas_url(row.get("applicationLink"))
            if not (title and company and url):
                continue
            restrictions = row.get("locationRestrictions")
            if not isinstance(restrictions, list):
                restrictions = []
            locations = [
                _text(item)
                for item in restrictions
                if isinstance(item, str) and _text(item)
            ]
            location_text = ", ".join(dict.fromkeys(locations))[:512]

            seniority_raw = row.get("seniority")
            if isinstance(seniority_raw, list):
                seniority = ", ".join(
                    _text(item) for item in seniority_raw if isinstance(item, str)
                )[:128]
            else:
                seniority = _text(seniority_raw)[:128]

            # Himalayas guid path is stable and unique; keep extern_id within
            # the ORM column limit even if an upstream slug changes shape.
            extern_id = (urlsplit(canonical or url).path.rstrip("/").split("/")[-1])[:255]
            description = _clip(row.get("description") or row.get("excerpt"))
            job = SourceJob(
                source="himalayas",
                extern_id=extern_id,
                title=title[:512],
                company_name=company[:255],
                url=url,
                location=location_text or "Remote (worldwide)",
                remote_allowed=True,
                employment_type=_text(row.get("employmentType"))[:128] or None,
                salary_range=_himalayas_salary(row),
                job_description=description,
                posted_date=_himalayas_date(row.get("pubDate")),
                expires_date=_himalayas_date(row.get("expiryDate")),
                seniority=seniority or None,
                source_name="Himalayas",
                attribution_url="https://himalayas.app/",
            )
            if _matches(job, keywords, location):
                jobs.append(job)
            if len(jobs) >= limit:
                return jobs
    return jobs


_FETCHERS = {
    "arbeitnow": fetch_arbeitnow,
    "remotive": fetch_remotive,
    "adzuna": fetch_adzuna,
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "himalayas": fetch_himalayas,
}


def _split_source_token(token: str) -> tuple[str, Optional[str]]:
    clean = token.strip()
    if ":" in clean:
        base, slug = clean.split(":", 1)
        return base.strip().lower(), slug.strip() or None
    return clean.lower(), None


def supported_sources() -> list[dict[str, Any]]:
    """Describe every source without exposing credentials."""
    return [
        {
            "id": "arbeitnow",
            "name": "Arbeitnow",
            "url": "https://www.arbeitnow.com/api",
            "free": True,
            "credentials_required": False,
            "coverage": "Europe-heavy; remote roles included",
        },
        {
            "id": "remotive",
            "name": "Remotive",
            "url": "https://remotive.com/api/remote-jobs",
            "free": True,
            "credentials_required": False,
            "coverage": "Remote roles worldwide",
        },
        {
            "id": "adzuna",
            "name": "Adzuna",
            "url": "https://developer.adzuna.com/activedocs/",
            "free": True,
            "credentials_required": True,
            "coverage": "Country-specific; India (in) supported",
        },
        {
            "id": "greenhouse",
            "name": "Greenhouse Public Boards",
            "url": "https://boards-api.greenhouse.io/v1/boards",
            "free": True,
            "credentials_required": False,
            "coverage": "Company career boards via 'greenhouse:<board_slug>'",
        },
        {
            "id": "lever",
            "name": "Lever Public Postings",
            "url": "https://api.lever.co/v0/postings",
            "free": True,
            "credentials_required": False,
            "coverage": "Company career boards via 'lever:<board_slug>'",
        },
        {
            "id": "ashby",
            "name": "Ashby Public Boards",
            "url": "https://api.ashbyhq.com/posting-api/job-board",
            "free": True,
            "credentials_required": False,
            "coverage": "Company career boards via 'ashby:<board_slug>'",
        },
        {
            "id": "himalayas",
            "name": "Himalayas Public Jobs",
            "url": "https://himalayas.app/jobs/api",
            "free": True,
            "credentials_required": False,
            "coverage": "Remote roles, country restrictions listed in the location",
        },
    ]


_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _retryable_source_error(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUS
    return False


async def _fetch_with_retry(
    base: str,
    slug: Optional[str],
    http_client: httpx.AsyncClient,
    *,
    keywords: str,
    location: str,
    limit: int,
) -> list[SourceJob]:
    """Run one public fetcher with one bounded retry for transient failures.

    Authentication/configuration errors (``SourceNotConfigured``) are never
    retried.  Only transport errors, timeouts and 429/5xx responses get the
    single retry; this avoids turning an unavailable provider into load.
    """
    last: Optional[Exception] = None
    for attempt in range(2):
        try:
            if base in {"greenhouse", "lever", "ashby"}:
                return await _FETCHERS[base](
                    http_client,
                    keywords=keywords,
                    location=location,
                    limit=limit,
                    board_slug=slug,
                )
            return await _FETCHERS[base](
                http_client,
                keywords=keywords,
                location=location,
                limit=limit,
            )
        except SourceNotConfigured:
            raise
        except Exception as exc:  # noqa: BLE001 - re-raised below when final
            last = exc
            if attempt == 1 or not _retryable_source_error(exc):
                raise
            await asyncio.sleep(0.25 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


async def discover(
    *,
    keywords: str = "",
    location: str = "",
    sources: Iterable[str] = ("arbeitnow", "remotive", "himalayas"),
    limit: int = 50,
    client: Optional[httpx.AsyncClient] = None,
) -> tuple[list[SourceJob], list[dict[str, str]]]:
    """Fetch enabled sources, isolating failures per source.

    Returns the normalized jobs and a list of ``{source, reason}`` entries for
    sources that were unavailable.  The caller can display those reasons without
    pretending the search succeeded everywhere.
    """
    selected = [s.strip() for s in sources if s and s.strip()]
    parsed_selected = [(raw, *_split_source_token(raw)) for raw in selected]
    unknown = sorted({raw for raw, base, _ in parsed_selected if base not in _FETCHERS})
    unavailable: list[dict[str, str]] = [
        {"source": source, "reason": "unsupported source"} for source in unknown
    ]

    jobs: list[SourceJob] = []
    seen_urls: set[str] = set()
    seen_externs: set[tuple[str, str]] = set()
    owns_client = client is None
    http_client = client or httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=False,
    )
    try:
        active_items = [(raw, base, slug) for raw, base, slug in parsed_selected if base in _FETCHERS]
        coros = [
            _fetch_with_retry(
                base,
                slug,
                http_client,
                keywords=keywords,
                location=location,
                limit=limit,
            )
            for _, base, slug in active_items
        ]
        results = await asyncio.gather(*coros, return_exceptions=True)
        batches: list[list[SourceJob]] = []
        for (raw, _, _), res in zip(active_items, results):
            if isinstance(res, SourceNotConfigured):
                unavailable.append({"source": raw, "reason": str(res)})
            elif isinstance(res, Exception):
                unavailable.append(
                    {
                        "source": raw,
                        "reason": f"source unavailable ({type(res).__name__})",
                    }
                )
            else:
                batches.append(list(res))

        # Round-robin interleave so earlier sources do not starve later sources.
        idx = 0
        today = date.today()
        while len(jobs) < limit:
            progressed = False
            for batch in batches:
                if idx < len(batch):
                    progressed = True
                    job = batch[idx]
                    ext_key = (job.source, job.extern_id) if job.extern_id else None
                    # An upstream expiry date is stronger evidence than a
                    # recent-looking search index.  Never persist a job whose
                    # declared deadline has already passed.
                    if job.expires_date is not None and job.expires_date < today:
                        continue
                    if job.url and job.url not in seen_urls and (ext_key is None or ext_key not in seen_externs):
                        seen_urls.add(job.url)
                        if ext_key is not None:
                            seen_externs.add(ext_key)
                        jobs.append(job)
                        if len(jobs) >= limit:
                            break
            if not progressed:
                break
            idx += 1
    finally:
        if owns_client:
            await http_client.aclose()
    return jobs[:limit], unavailable
