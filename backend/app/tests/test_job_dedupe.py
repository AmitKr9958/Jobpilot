"""Fuzzy deduplication tests with a labelled pair dataset.

Precision is prioritised over recall: distinct vacancies (different location,
seniority, company or title) must never be auto-merged.
"""

from __future__ import annotations

from backend.app.services.job_dedupe import (
    assess_pair,
    canonical_url,
    find_duplicates,
    locations_compatible,
    normalize_company,
    normalize_title,
)


def _job(**overrides):
    base = {
        "id": 1,
        "source": "greenhouse",
        "extern_id": "gh-100",
        "company_name": "Northwind Analytics, Inc.",
        "title": "Senior Power BI Developer",
        "location": "Noida, India",
        "job_description": (
            "Build executive Power BI dashboards with DAX, SQL and Power Query. "
            "Partner with data engineering on semantic models and Microsoft Fabric."
        ),
        "url": "https://boards.greenhouse.io/northwind/jobs/100",
    }
    # A different posting URL means a different external record unless the test
    # explicitly supplies its own extern_id.
    if "url" in overrides and "extern_id" not in overrides:
        overrides["extern_id"] = None
    base.update(overrides)
    return base


# ---- normalization -------------------------------------------------------

def test_url_tracking_parameters_are_ignored():
    assert canonical_url("https://x.com/jobs/1?utm_source=a&ref=b&id=7") == canonical_url(
        "https://x.com/jobs/1?id=7"
    )
    assert canonical_url("https://X.com/jobs/1/") == canonical_url("https://x.com/jobs/1")


def test_company_and_title_normalization():
    assert normalize_company("ACME Pvt. Ltd.") == normalize_company("Acme")
    assert normalize_title("Sr. Power BI Developer (Remote)") == normalize_title(
        "Senior Power BI Developer"
    )


def test_location_compatibility():
    assert locations_compatible("Noida, India", "Noida") is True
    assert locations_compatible("Noida, India", "Hyderabad, India") is False
    assert locations_compatible("Remote", "Delhi") is True
    assert locations_compatible("", "Delhi") is True  # unknown is not evidence


# ---- labelled pair dataset ----------------------------------------------

LABELLED = [
    # (label, left, right, decision)
    ("exact-url-tracking", _job(), _job(url="https://boards.greenhouse.io/northwind/jobs/100?utm_campaign=x"), "exact"),
    ("exact-source-id", _job(), _job(id=2, url="https://other.example/1", source="greenhouse", extern_id="gh-100"), "exact"),
    ("company-spelling", _job(), _job(id=3, source="lever", extern_id="lv-1", company_name="ACME Pvt Ltd", title="Senior Power BI Developer", location="Noida, India", job_description="Build executive Power BI dashboards with DAX, SQL and Power Query. Partner with data engineering on semantic models and Microsoft Fabric.", url="https://jobs.lever.co/acme/1"), "separate-or-review"),
    ("seniority-abbreviation", _job(), _job(id=4, company_name="Northwind Analytics", title="Sr Power BI Developer", location="Noida", url="https://jobs.lever.co/northwind/1"), "high"),
    ("same-title-different-city", _job(), _job(id=5, company_name="Northwind Analytics", title="Senior Power BI Developer", location="Hyderabad, India", url="https://jobs.lever.co/northwind/2"), "separate"),
    ("same-company-different-role", _job(), _job(id=6, company_name="Northwind Analytics", title="Registered Nurse", location="Noida", job_description="Patient care", url="https://jobs.lever.co/northwind/3"), "separate"),
    ("different-company-same-title", _job(), _job(id=7, company_name="Contoso", title="Senior Power BI Developer", location="Noida", url="https://jobs.lever.co/contoso/1"), "separate-or-review"),
    ("same-role-same-site", _job(), _job(id=8, company_name="Northwind Analytics", title="Senior Power BI Developer", location="Noida, India", url="https://jobs.lever.co/northwind/4"), "high"),
]


def test_labelled_dataset_precision_and_recall():
    auto_true_positive = auto_false_positive = 0
    positives = 0
    for label, left, right, expected in LABELLED:
        assessment = assess_pair(left, right)
        auto = assessment.decision in {"exact", "high"}
        if expected in {"exact", "high"}:
            positives += 1
            if auto:
                auto_true_positive += 1
        else:
            if auto:
                auto_false_positive += 1
                print("FALSE POSITIVE:", label, assessment)
        if expected == "separate":
            assert assessment.decision == "separate", (label, assessment)
        if expected == "separate-or-review":
            assert assessment.decision != "high", (label, assessment)
    precision = auto_true_positive / max(1, auto_true_positive + auto_false_positive)
    recall = auto_true_positive / max(1, positives)
    assert precision == 1.0, f"precision {precision}"
    assert recall >= 0.8, f"recall {recall}"


def test_identical_title_different_city_is_never_high():
    a = _job()
    b = _job(id=9, location="Hyderabad, India", url="https://jobs.lever.co/northwind/9")
    assert assess_pair(a, b).decision != "high"


def test_find_duplicates_returns_evidence_and_orders_by_score():
    target = _job()
    candidates = [
        _job(id=10, company_name="Northwind Analytics", title="Sr Power BI Developer", location="Noida", url="https://jobs.lever.co/northwind/10"),
        _job(id=11, location="Hyderabad, India", url="https://jobs.lever.co/northwind/11"),
        _job(id=12, company_name="Northwind Analytics", title="Data Engineer", url="https://jobs.lever.co/northwind/12"),
    ]
    found = find_duplicates(target, candidates)
    assert found, "expected at least one duplicate candidate"
    assert all(item["decision"] in {"exact", "high", "review"} for item in found)
    assert all(item["evidence"] for item in found)
    assert found == sorted(found, key=lambda item: item["score"], reverse=True)
    # The different-city and different-role records must not be high-confidence duplicates.
    ids = {item["job"]["id"]: item["decision"] for item in found}
    assert ids.get(11) != "high"
    assert ids.get(12) != "high"
