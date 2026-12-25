"""Compatibility facade for JobPilot's canonical public job-source clients.

The canonical asynchronous discovery pipeline is
``services.job_sources.discover`` (used by ``POST /api/v1/jobs/discover``).
This module used to contain a stale stub that claimed every live provider was
unavailable.  That was no longer true: Arbeitnow, Remotive, Himalayas and the
Greenhouse/Lever/Ashby public posting APIs are zero-credential adapters in
``job_sources.py``.  Public sources now delegate to those adapters so code
that uses this legacy interface observes the same real availability as the
API.

Sources that really do require credentials (Naukri, LinkedIn, Workday, ...)
remain fail-closed and report the missing credential.  Synthetic fixture data
(SFD) is still available for tests and is always labelled as synthetic.
"""

from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import job_sources

# Source identifiers currently understood (mirrors the Job.model `source` enum).
PUBLIC_LIVE_SOURCES = {
    "arbeitnow",
    "remotive",
    "himalayas",
    "greenhouse",
    "lever",
    "ashby",
    "adzuna",
}
GATED_LIVE_SOURCES = {
    "naukri",
    "indeed",
    "linkedin",
    "foundit",
    "glassdoor",
    "wellfound",
    "instahyre",
    "cutshort",
    "workday",
    "smartrecruiters",
    "career_portal",
}
LIVE_SOURCES = PUBLIC_LIVE_SOURCES | GATED_LIVE_SOURCES

# Labeled synthetic fixture data.  These are ONLY for testing the storage +
# search + filter layer; they must never be routed to a real job poster.
SFD_JOBS: List[Dict[str, Any]] = [
    {
        "source": "sfd",
        "title": "Senior Power BI Developer",
        "url": "https://sfd.example.com/job/powerbi-001",
        "location": "Gurugram, Delhi NCR",
        "employment_type": "Full Time",
        "salary_range": "28-42 LPA",
        "experience_min": 6,
        "experience_max": 12,
        "seniority": "Senior",
        "job_description": "Build and maintain Power BI data models, DAX measures, "
        "Power Query M pipelines, and paginated reports. Work with SQL Server "
        "and Azure SQL. Strong data modeling and performance-tuning skills.",
        "company_name": "Example Corp",
    },
    {
        "source": "sfd",
        "title": "BI Lead",
        "url": "https://sfd.example.com/job/bi-lead-002",
        "location": "Remote",
        "employment_type": "Full Time",
        "salary_range": "36-54 LPA",
        "experience_min": 8,
        "experience_max": 15,
        "seniority": "Lead",
        "job_description": "Lead a team of analysts building BI dashboards on "
        "Microsoft Fabric and Power BI Service. Translate business requirements "
        "into data models, enforce governance, and mentor staff.",
        "company_name": "Example Corp",
    },
    {
        "source": "sfd",
        "title": "Data Analyst (SQL + Tableau)",
        "url": "https://sfd.example.com/job/da-003",
        "location": "Noida",
        "employment_type": "Contract",
        "salary_range": "10-18 LPA",
        "experience_min": 3,
        "experience_max": 6,
        "seniority": "Mid",
        "job_description": "Write complex SQL queries, build Tableau dashboards, "
        "and support ETL workloads. Familiarity with Power BI is a plus.",
        "company_name": "Example Ltd",
    },
]

PROVIDER_RESULT_LABEL = (
    "SYNTHETIC FIXTURE DATA (SFD) - do not present as live"
)


class ProviderResult:
    """Outcome of a single source fetch.

    available=False always means "no fabricated records"; the caller should
    surface `reason` to the user and route to SFD or skip.
    """

    def __init__(
        self,
        source: str,
        url: str,
        available: bool,
        matches: List[Dict[str, Any]],
        reason: str = "",
        credentials: Optional[List[str]] = None,
    ) -> None:
        self.source = source
        self.url = url
        self.available = available
        self.matches = matches
        self.reason = reason
        self.credentials = credentials or []

    def dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "url": self.url,
            "available": self.available,
            "matches": self.matches,
            "reason": self.reason,
            "credentials": self.credentials,
        }


ProviderFn = Callable[[str, Dict[str, Any]], "ProviderResult"]


def _sfd_provider(source: str, config: Dict[str, Any]) -> ProviderResult:
    matches = [
        {
            **job,
            "_label": "SYNTHETIC FIXTURE DATA (SFD) - do not present as live",
        }
        for job in SFD_JOBS
    ]
    return ProviderResult(
        source=source,
        url="https://sfd.example.com/synthetic",
        available=True,
        matches=matches,
        reason="synthetic fixture data (SFD); for testing only",
    )


def _run_async(coro):
    """Run a coroutine from this synchronous compatibility API.

    If a caller is already inside an event loop, running ``asyncio.run`` there
    would raise.  A short-lived worker thread keeps the legacy sync contract
    usable in both contexts without changing the canonical async pipeline.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


def _gated_provider(source: str) -> ProviderResult:
    credential = {
        "naukri": "NAUKRI_API_TOKEN",
        "indeed": "INDEED_API_KEY",
        "linkedin": "LINKEDIN_DEV_KEY + session cookies",
        "foundit": "FOUNDIT_API_KEY",
        "glassdoor": "GLASSDOOR_API_KEY",
        "wellfound": "WELLFOUND_API_KEY",
        "instahyre": "INSTAHYRE_API_KEY",
        "cutshort": "CUTSHORT_API_KEY",
        "workday": "WORKDAY_API_CLIENT_ID + SECRET",
        "smartrecruiters": "SMARTRECRUITERS_API_KEY",
        "career_portal": "ENTERPRISE_CERT + SSO",
    }.get(source)
    if not credential:
        return ProviderResult(
            source=source,
            url="",
            available=False,
            matches=[],
            reason=f"unsupported source: {source}",
            credentials=["unsupported source"],
        )
    return ProviderResult(
        source=source,
        url="",
        available=False,
        matches=[],
        reason=f"requires provider credentials ({credential}); no authorized adapter is configured",
        credentials=[credential],
    )


def _source_job_dict(job: Any) -> Dict[str, Any]:
    return {
        "source": job.source,
        "extern_id": job.extern_id,
        "title": job.title,
        "company_name": job.company_name,
        "url": job.url,
        "location": job.location,
        "remote_allowed": job.remote_allowed,
        "employment_type": job.employment_type,
        "salary_range": job.salary_range,
        "job_description": job.job_description,
        "posted_date": job.posted_date.isoformat() if job.posted_date else None,
        "expires_date": job.expires_date.isoformat() if job.expires_date else None,
        "seniority": job.seniority,
        "source_name": job.source_name,
        "attribution_url": job.attribution_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def _live_provider(source: str, config: Dict[str, Any]) -> ProviderResult:
    """Fetch a real provider through the canonical ``job_sources`` clients."""
    if source in GATED_LIVE_SOURCES:
        return _gated_provider(source)
    if source not in PUBLIC_LIVE_SOURCES:
        return ProviderResult(
            source=source,
            url="",
            available=False,
            matches=[],
            reason=f"unsupported source: {source}",
            credentials=["unsupported source"],
        )

    config = dict(config or {})
    client = config.pop("client", None)
    slug = config.get("board_slug") or config.get("slug")
    source_token = f"{source}:{slug}" if slug else source
    if source in {"greenhouse", "lever", "ashby"} and not slug:
        env_key = f"JOB_BOARD_{source.upper()}_SLUGS"
        if not os.environ.get(env_key, "").strip():
            return ProviderResult(
                source=source,
                url="",
                available=False,
                matches=[],
                reason=(
                    f"pass board_slug as '{source}:<company_slug>' or configure {env_key}"
                ),
                credentials=[env_key],
            )

    try:
        limit = max(1, min(int(config.get("limit", 50)), 100))
        jobs, unavailable = _run_async(
            job_sources.discover(
                keywords=str(config.get("keywords") or ""),
                location=str(config.get("location") or ""),
                sources=[source_token],
                limit=limit,
                client=client,
            )
        )
    except Exception as exc:  # noqa: BLE001 - provider failure is data, not a crash
        return ProviderResult(
            source=source,
            url="",
            available=False,
            matches=[],
            reason=f"source unavailable ({type(exc).__name__})",
        )

    if unavailable:
        reason = "; ".join(
            str(entry.get("reason") or "source unavailable")
            for entry in unavailable
            if isinstance(entry, dict)
        )
        credentials = []
        if source in {"greenhouse", "lever", "ashby"}:
            credentials.append(f"JOB_BOARD_{source.upper()}_SLUGS")
        return ProviderResult(
            source=source,
            url="",
            available=False,
            matches=[],
            reason=reason or "source unavailable",
            credentials=credentials,
        )

    matches = [_source_job_dict(job) for job in jobs]
    return ProviderResult(
        source=source,
        url=jobs[0].attribution_url if jobs else "",
        available=True,
        matches=matches,
        reason="no matching jobs returned" if not matches else "live provider response",
    )


PROVIDER_REGISTRY: Dict[str, ProviderFn] = {
    "sfd": _sfd_provider,
    **{s: _live_provider for s in LIVE_SOURCES},
}


def fetch_source_jobs(
    source: str, *, config: Optional[Dict[str, Any]] = None
) -> ProviderResult:
    """Fetch jobs from `source` via the integration interface.

    Args:
        source: Lowercased source identifier.
        config: Optional source-specific config (credentials, filters, etc.).

    Returns:
        ProviderResult.  ``available`` reflects the real provider outcome;
        live adapters never produce synthetic records.
    """
    config = config or {}
    provider = PROVIDER_REGISTRY.get(source.lower())
    if provider is None:
        return ProviderResult(
            source=source,
            url="",
            available=False,
            matches=[],
            reason=f"unsupported source: {source}",
            credentials=["unsupported source"],
        )
    return provider(source.lower(), config)
