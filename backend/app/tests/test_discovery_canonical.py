"""Canonical live discovery: public adapters, retry, expiry and legacy facade."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from backend.app.services import job_discovery, job_sources
from backend.app.services.job_sources import SourceJob


HIMALAYAS_SEARCH = "/jobs/api/search"


def _himalayas_row(
    *,
    title: str = "Automation Analytics Solutions Architect",
    slug: str = "automation-analytics-solutions-architect",
    description: str = "<p>Lead Power BI and Microsoft Fabric architecture.</p>",
    expiry: int = 1802875347,
    company: str = "ABB",
):
    return {
        "title": title,
        "companyName": company,
        "companySlug": "global-abb",
        "employmentType": "Full Time",
        "minSalary": 123,
        "maxSalary": 456,
        "currency": "USD",
        "salaryPeriod": "annual",
        "seniority": ["Senior"],
        "locationRestrictions": ["Czechia", "India", "Poland"],
        "pubDate": 1797691348,
        "expiryDate": expiry,
        "description": description,
        "applicationLink": (
            f"https://himalayas.app/companies/global-abb/jobs/{slug}?utm_source=api"
        ),
        "guid": f"https://himalayas.app/companies/global-abb/jobs/{slug}",
    }


@pytest.mark.asyncio
async def test_himalayas_adapter_paginates_normalizes_and_rejects_foreign_links():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == HIMALAYAS_SEARCH
        assert request.url.params.get("country") == "India"
        page = int(request.url.params.get("page", "1"))
        calls.append(page)
        if page == 1:
            bad = _himalayas_row(slug="bad-host")
            bad["guid"] = "https://evil.example/job"
            bad["applicationLink"] = "https://evil.example/apply"
            expired = _himalayas_row(slug="expired-role", expiry=1)
            return httpx.Response(200, json={"jobs": [_himalayas_row(), bad, expired]})
        if page == 2:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        _himalayas_row(
                            title="Senior BI Platform and Analytics Engineer",
                            slug="senior-bi-platform-and-analytics-engineer",
                            company="KBR, Inc.",
                            description="<p>Administer Microsoft Power BI at enterprise scale.</p>",
                        )
                    ]
                },
            )
        return httpx.Response(200, json={"jobs": []})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http_client:
        jobs, unavailable = await job_sources.discover(
            keywords="Power BI",
            location="India",
            sources=["himalayas"],
            limit=10,
            client=http_client,
        )

    assert unavailable == []
    assert calls[:3] == [1, 2, 3], "empty page must be requested before stopping"
    assert [job.title for job in jobs] == [
        "Automation Analytics Solutions Architect",
        "Senior BI Platform and Analytics Engineer",
    ]
    first = jobs[0]
    assert first.source == "himalayas"
    assert first.company_name == "ABB"
    assert first.url.endswith("/automation-analytics-solutions-architect")
    assert "utm_source" not in first.url
    assert first.location == "Czechia, India, Poland"
    assert first.remote_allowed is True
    assert first.employment_type == "Full Time"
    assert first.salary_range == "123 - 456 USD annual"
    assert first.posted_date == date(2026, 12, 19)
    assert first.expires_date is not None
    assert first.seniority == "Senior"
    assert first.source_name == "Himalayas"
    assert first.attribution_url == "https://himalayas.app/"
    assert "bad-host" not in {job.extern_id for job in jobs}
    assert "expired-role" not in {job.extern_id for job in jobs}

    descriptor = next(
        row for row in job_sources.supported_sources() if row["id"] == "himalayas"
    )
    assert descriptor["credentials_required"] is False
    assert descriptor["free"] is True


@pytest.mark.asyncio
async def test_discover_retries_a_transient_503_once_for_a_public_provider():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, text="temporary")
        if request.url.path != HIMALAYAS_SEARCH:
            return httpx.Response(404)
        if int(request.url.params.get("page", "1")) == 1:
            return httpx.Response(200, json={"jobs": [_himalayas_row()]})
        return httpx.Response(200, json={"jobs": []})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http_client:
        jobs, unavailable = await job_sources.discover(
            keywords="Power BI",
            sources=["himalayas"],
            limit=5,
            client=http_client,
        )

    # First request is the transient 503; the retry then requests page 1 and
    # the empty page 2 that proves exhaustion.
    assert attempts == 3
    assert unavailable == []
    assert [job.title for job in jobs] == ["Automation Analytics Solutions Architect"]


def test_legacy_discovery_facade_uses_canonical_real_adapter(monkeypatch):
    calls: list[dict] = []

    async def fake_discover(*, keywords="", location="", sources=(), limit=50, client=None):
        calls.append(
            {
                "keywords": keywords,
                "location": location,
                "sources": list(sources),
                "limit": limit,
                "client": client,
            }
        )
        return (
            [
                SourceJob(
                    source="himalayas",
                    extern_id="real-role-1",
                    title="Automation Analytics Solutions Architect",
                    company_name="ABB",
                    url="https://himalayas.app/companies/global-abb/jobs/real-role-1",
                    location="India",
                    remote_allowed=True,
                    job_description="Power BI and Microsoft Fabric",
                    posted_date=date(2026, 12, 19),
                    source_name="Himalayas",
                    attribution_url="https://himalayas.app/",
                )
            ],
            [],
        )

    monkeypatch.setattr(job_sources, "discover", fake_discover)
    result = job_discovery.fetch_source_jobs(
        "himalayas",
        config={"keywords": "Power BI", "location": "India", "limit": 3},
    )

    assert result.available is True
    assert result.reason == "live provider response"
    assert len(result.matches) == 1
    assert result.matches[0]["source"] == "himalayas"
    assert result.matches[0]["title"] == "Automation Analytics Solutions Architect"
    assert result.matches[0]["company_name"] == "ABB"
    assert result.matches[0]["retrieved_at"]
    assert calls == [
        {
            "keywords": "Power BI",
            "location": "India",
            "sources": ["himalayas"],
            "limit": 3,
            "client": None,
        }
    ]


def test_legacy_facade_does_not_claim_unconfigured_board_is_available(monkeypatch):
    monkeypatch.delenv("JOB_BOARD_GREENHOUSE_SLUGS", raising=False)
    result = job_discovery.fetch_source_jobs("greenhouse")
    assert result.available is False
    assert result.matches == []
    assert "JOB_BOARD_GREENHOUSE_SLUGS" in result.credentials
    assert "board_slug" in result.reason


def test_legacy_facade_preserves_fail_closed_gated_sources():
    for source in ("naukri", "linkedin", "workday"):
        result = job_discovery.fetch_source_jobs(source)
        assert result.available is False
        assert result.matches == []
        assert result.credentials
        assert "credentials" in result.reason


def test_himalayas_country_mapping_only_narrows_known_locations():
    assert job_sources._himalayas_country("India") == "India"
    assert job_sources._himalayas_country("Pune") == "India"
    assert job_sources._himalayas_country("Gurgaon") == "India"
    assert job_sources._himalayas_country("Germany") == "Germany"
    assert job_sources._himalayas_country("Remote") is None
    assert job_sources._himalayas_country("Atlantis") is None


def test_discover_request_defaults_include_the_public_himalayas_api():
    from backend.app.schemas import JobDiscoverIn

    payload = JobDiscoverIn()
    assert payload.sources == ["arbeitnow", "remotive", "himalayas"]


def test_keyword_discovery_requires_whole_tokens_and_a_relevant_title():
    from backend.app.services.job_sources import _matches

    unrelated = SourceJob(
        source="himalayas",
        extern_id="billing",
        title="Sr. Finance Manager",
        company_name="Billing Corp",
        url="https://himalayas.app/jobs/billing",
        location="India",
        remote_allowed=True,
        job_description="Own billing operations and partner with the Power BI team.",
    )
    assert _matches(unrelated, "Power BI", "India") is False

    relevant = SourceJob(
        source="himalayas",
        extern_id="analytics",
        title="Automation Analytics Solutions Architect",
        company_name="ABB",
        url="https://himalayas.app/jobs/analytics",
        location="Czechia, India, Poland",
        remote_allowed=True,
        job_description="Design semantic models with Power BI and Fabric.",
    )
    assert _matches(relevant, "Power BI", "India") is True

    direct = SourceJob(
        source="himalayas",
        extern_id="bi",
        title="Senior BI Platform and Analytics Engineer",
        company_name="KBR",
        url="https://himalayas.app/jobs/bi",
        location="India",
        remote_allowed=True,
        job_description="Administer enterprise Power BI and SSAS platforms.",
    )
    assert _matches(direct, "Power BI", "India") is True
    assert _matches(direct, "Power BI", "Delhi NCR") is False
