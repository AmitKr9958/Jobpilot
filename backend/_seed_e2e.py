"""DEV/TEST-ONLY seed data for local end-to-end job-discovery tests.

This script exists so the local E2E harness can exercise real job discovery,
matching, duplicate detection and saved-jobs flows without an admin account and
without touching any scraped or production data.

Safety rules (enforced, not just documented):
  * refuses to run unless ENVIRONMENT is a local/test value;
  * only inserts fixture rows, never deletes existing rows;
  * idempotent: a fixture whose URL already exists is skipped;
  * no network access, no external providers.

Usage (from the backend directory):
    $env:DATABASE_URL='sqlite:///./data/verify350.db'
    $env:ENVIRONMENT='test'
    .\.venv\Scripts\python.exe _seed_e2e.py
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta

_NON_PROD = {"development", "dev", "test", "testing", "local"}

_COMPANIES = [
    {
        "name": "Contoso Analytics Pvt Ltd",
        "industry": "Analytics & BI Consulting",
        "website": "https://contoso-analytics.example",
        "company_size": "201-500",
        "hq_location": "Noida, India",
        "tech_stack": "Power BI, DAX, SQL, Azure, Microsoft Fabric",
        "description": (
            "Contoso Analytics is a business-intelligence consultancy building "
            "semantic models and reporting platforms for finance and retail clients."
        ),
        "career_page_url": "https://contoso-analytics.example/careers",
    },
    {
        "name": "Northwind Data Solutions",
        "industry": "Data Platform Engineering",
        "website": "https://northwind-data.example",
        "company_size": "51-200",
        "hq_location": "Bengaluru, India",
        "tech_stack": "Power BI, Power Query, Snowflake, dbt, Python",
        "description": (
            "Northwind Data Solutions delivers cloud data platforms and managed "
            "analytics for mid-market manufacturers."
        ),
        "career_page_url": "https://northwind-data.example/jobs",
    },
    {
        "name": "Adventure Works Retail",
        "industry": "Retail",
        "website": "https://adventure-works.example",
        "company_size": "1000+",
        "hq_location": "Gurugram, India",
        "tech_stack": "SQL, Power BI, Excel, Tableau",
        "description": "Adventure Works Retail operates omnichannel stores across India.",
        "career_page_url": "https://adventure-works.example/careers",
    },
]

# A deliberately overlapping duplicate pair (same employer/title/city, different
# source + URL) so duplicate detection can be verified through the public API.
_JOBS = [
    {
        "source": "career_portal",
        "extern_id": "contoso-sr-pbi-001",
        "company_name": "Contoso Analytics Pvt Ltd",
        "title": "Senior Power BI Developer",
        "location": "Noida, India",
        "remote_allowed": False,
        "employment_type": "Full Time",
        "salary_range": "INR 25,00,000 - 40,00,000",
        "experience_min": 6,
        "experience_max": 10,
        "seniority": "senior",
        "posted_days_ago": 2,
        "url": "https://contoso-analytics.example/careers/senior-power-bi-developer-001",
        "description": (
            "We are hiring a Senior Power BI Developer to own semantic models and "
            "executive dashboards. Required: Power BI, DAX, Power Query, SQL, "
            "star-schema data modelling, row-level security. Nice to have: "
            "Microsoft Fabric, Azure Data Factory, Python. You will lead a small "
            "team, partner with finance stakeholders and own report performance."
        ),
    },
    {
        "source": "linkedin",
        "extern_id": "contoso-sr-pbi-001-dup",
        "company_name": "Contoso Analytics Pvt Ltd",
        "title": "Senior Power BI Developer",
        "location": "Noida, India",
        "remote_allowed": False,
        "employment_type": "Full Time",
        "salary_range": "INR 25,00,000 - 40,00,000",
        "experience_min": 6,
        "experience_max": 10,
        "seniority": "senior",
        "posted_days_ago": 3,
        "url": "https://www.linkedin.example/jobs/view/contoso-senior-power-bi-developer",
        "description": (
            "Senior Power BI Developer — Contoso Analytics. Power BI, DAX, SQL, "
            "semantic modelling, dashboard performance tuning."
        ),
    },
    {
        "source": "greenhouse",
        "extern_id": "northwind-bi-lead-002",
        "company_name": "Northwind Data Solutions",
        "title": "BI Lead",
        "location": "Bengaluru, India",
        "remote_allowed": True,
        "employment_type": "Full Time",
        "salary_range": "INR 30,00,000 - 45,00,000",
        "experience_min": 8,
        "experience_max": 12,
        "seniority": "lead",
        "posted_days_ago": 5,
        "url": "https://boards.greenhouse.example/northwind/jobs/bi-lead-002",
        "description": (
            "BI Lead to build the analytics practice. Own Power BI governance, "
            "Power Query dataflows, Snowflake consumption models and a team of four "
            "analysts. Required: Power BI, SQL, DAX, stakeholder management. "
            "Remote-friendly within India."
        ),
    },
    {
        "source": "lever",
        "extern_id": "adventure-sr-analyst-003",
        "company_name": "Adventure Works Retail",
        "title": "Senior Data Analyst",
        "location": "Gurugram, India",
        "remote_allowed": False,
        "employment_type": "Full Time",
        "salary_range": "INR 18,00,000 - 26,00,000",
        "experience_min": 5,
        "experience_max": 8,
        "seniority": "senior",
        "posted_days_ago": 9,
        "url": "https://jobs.lever.example/adventure-works/senior-data-analyst-003",
        "description": (
            "Senior Data Analyst for retail merchandising. SQL, Power BI, dashboard "
            "development, A/B test readouts, inventory analytics. Exposure to "
            "Tableau is a plus."
        ),
    },
    {
        "source": "career_portal",
        "extern_id": "contoso-analytics-engineer-004",
        "company_name": "Contoso Analytics Pvt Ltd",
        "title": "Analytics Engineer",
        "location": "Remote, India",
        "remote_allowed": True,
        "employment_type": "Contract",
        "salary_range": "INR 20,00,000 - 28,00,000",
        "experience_min": 3,
        "experience_max": 6,
        "seniority": "mid",
        "posted_days_ago": 1,
        "url": "https://contoso-analytics.example/careers/analytics-engineer-004",
        "description": (
            "Analytics Engineer to model warehouse data for BI consumption. SQL, "
            "dbt, Power BI semantic models, DAX basics, testing and documentation."
        ),
    },
    {
        "source": "naukri",
        "extern_id": "northwind-power-query-dev-005",
        "company_name": "Northwind Data Solutions",
        "title": "Power Query Developer",
        "location": "Pune, India",
        "remote_allowed": True,
        "employment_type": "Full Time",
        "salary_range": "INR 14,00,000 - 20,00,000",
        "experience_min": 2,
        "experience_max": 5,
        "seniority": "mid",
        "posted_days_ago": 20,
        "url": "https://www.naukri.example/job-listings/northwind-power-query-developer-005",
        "description": (
            "Build and maintain Power Query dataflows and Power BI datasets. "
            "SQL, M language, data cleansing, refresh orchestration."
        ),
    },
    {
        "source": "indeed",
        "extern_id": "adventure-reporting-analyst-006",
        "company_name": "Adventure Works Retail",
        "title": "Reporting Analyst",
        "location": "Gurugram, India",
        "remote_allowed": False,
        "employment_type": "Full Time",
        "salary_range": "INR 9,00,000 - 14,00,000",
        "experience_min": 1,
        "experience_max": 3,
        "seniority": "junior",
        "posted_days_ago": 45,
        "url": "https://www.indeed.example/viewjob?jk=adventure-reporting-analyst-006",
        "description": (
            "Reporting analyst producing weekly Excel and Power BI reports for "
            "store operations. SQL basics required."
        ),
    },
]


def _iso(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def main() -> int:
    environment = (os.environ.get("ENVIRONMENT") or "").strip().lower()
    if environment not in _NON_PROD:
        print(
            "Refusing to seed: ENVIRONMENT must be one of "
            f"{sorted(_NON_PROD)} (got {environment!r}).",
            file=sys.stderr,
        )
        return 2

    from app import models, schemas
    from app.db.session import SessionLocal
    from app.db.base import Base
    from app.db.session import engine
    from app.services import job as job_service

    Base.metadata.create_all(bind=engine)

    created_jobs = 0
    created_companies = 0
    with SessionLocal() as db:
        company_by_name: dict[str, int] = {}
        for data in _COMPANIES:
            company = (
                db.query(models.Company)
                .filter(models.Company.name == data["name"])
                .first()
            )
            if company is None:
                company = models.Company(**data)
                db.add(company)
                db.flush()
                created_companies += 1
            company_by_name[data["name"]] = company.id

        for data in _JOBS:
            if job_service.get_by_url(db, data["url"]) is not None:
                continue
            payload = schemas.JobCreate(
                company_id=company_by_name[data["company_name"]],
                company_name=data["company_name"],
                source=data["source"],
                extern_id=data["extern_id"],
                title=data["title"],
                location=data["location"],
                remote_allowed=data["remote_allowed"],
                employment_type=data["employment_type"],
                salary_range=data["salary_range"],
                experience_min=data["experience_min"],
                experience_max=data["experience_max"],
                seniority=data["seniority"],
                job_description=data["description"],
                url=data["url"],
                posted_date=_iso(data["posted_days_ago"]),
                job_status="active",
            )
            job_service.create(db, payload)
            created_jobs += 1
        db.commit()

    total_jobs = 0
    with SessionLocal() as db:
        total_jobs = db.query(models.Job).filter(models.Job.is_deleted != True).count()  # noqa: E712

    print(
        f"Seeded {created_jobs} job(s) and {created_companies} company(ies); "
        f"{total_jobs} active job(s) now available."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
