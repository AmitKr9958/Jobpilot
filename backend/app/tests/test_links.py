"""Bulk application-link parsing and queueing (unit + API).

The parsers are pure; the API tests use the standard registered-client fixture and
prove that a pasted list becomes assisted-queue items exactly once.
"""

from __future__ import annotations

import pytest

from backend.app.services import links


# --------------------------------------------------------------------------- pure

def test_extract_urls_keeps_order_and_dedupes():
    text = """
    Apply here: https://boards.greenhouse.io/acme/jobs/123?utm_source=mail
    and https://jobs.lever.co/globex/abc-def/ (referrer=linkedin)
    Duplicate: https://boards.greenhouse.io/acme/jobs/123?utm_campaign=x
    Not a link: ftp://example.com/file and mailto:a@b.c
    """
    found = links.extract_urls(text)
    assert len(found) == 2
    assert found[0].startswith("https://boards.greenhouse.io/acme/jobs/123")
    assert found[1].startswith("https://jobs.lever.co/globex/abc-def")


def test_canonical_url_strips_tracking_fragment_and_slash():
    a = links.canonical_url("https://ACME.wd1.myworkdayjobs.com/en-US/job/R1/?utm_source=x#top")
    b = links.canonical_url("https://acme.wd1.myworkdayjobs.com/en-US/job/R1")
    assert a == b == "https://acme.wd1.myworkdayjobs.com/en-US/job/R1"


def test_canonical_rejects_non_http():
    with pytest.raises(ValueError):
        links.canonical_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        links.canonical_url("/relative/path")


@pytest.mark.parametrize(
    "url, portal",
    [
        ("https://acme.wd1.myworkdayjobs.com/en-US/job/1", "workday"),
        ("https://boards.greenhouse.io/acme/jobs/1", "greenhouse"),
        ("https://jobs.lever.co/acme/1", "lever"),
        ("https://jobs.ashbyhq.com/acme/1", "ashby"),
        ("https://jobs.smartrecruiters.com/Acme/1", "smartrecruiters"),
        ("https://acme.icims.com/jobs/1", "icims"),
        ("https://acme.workable.com/j/1", "workable"),
        ("https://careers.acme.com/jobs/1", "company site"),
        ("https://example.org/apply", "company site"),
    ],
)
def test_classify_portal(url, portal):
    assert links.classify_portal(url) == portal


def test_company_hint_uses_board_slug_only():
    assert links.company_hint("https://boards.greenhouse.io/acme/jobs/1") == "Acme"
    assert links.company_hint("https://jobs.lever.co/globex/abc") == "Globex"
    assert links.company_hint("https://acme.wd1.myworkdayjobs.com/en-US/job/1") == "Acme"
    assert links.company_hint("https://careers.acme.com/jobs/1") is None


def test_build_rows_drops_invalid_and_marks_portal():
    rows = links.build_rows(
        "https://jobs.lever.co/acme/1\nnot a url\nhttps://boards.greenhouse.io/acme/jobs/2"
    )
    assert [r["portal_type"] for r in rows] == ["lever", "greenhouse"]
    assert rows[0]["company"] == "Acme"


def test_summarize_counts_by_portal():
    rows = links.build_rows(
        "https://jobs.lever.co/a/1\nhttps://jobs.lever.co/a/2\nhttps://boards.greenhouse.io/b/jobs/3"
    )
    assert links.summarize(rows) == {"lever": 2, "greenhouse": 1}


# --------------------------------------------------------------------------- API

def _auth(client, email: str = "links@example.com") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123", "full_name": "Links Test"},
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/v1/auth/login",
            data={"username": email, "password": "StrongPass123"},
        )
    assert resp.status_code in {200, 201}, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_parse_endpoint_is_a_dry_run(client):
    headers = _auth(client)
    resp = client.post(
        "/api/v1/links/parse",
        headers=headers,
        json={"text": "https://jobs.lever.co/acme/1 https://jobs.lever.co/acme/1"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    assert body["by_portal"] == {"lever": 1}
    assert body["items"][0]["company"] == "Acme"


def test_parse_requires_auth(client):
    resp = client.post("/api/v1/links/parse", json={"text": "https://jobs.lever.co/acme/1"})
    assert resp.status_code in {401, 403}


def test_queue_creates_items_once(client):
    headers = _auth(client, "links-queue@example.com")
    payload = {
        "text": (
            "https://boards.greenhouse.io/acme/jobs/123?utm_source=x\n"
            "https://acme.wd1.myworkdayjobs.com/en-US/job/R1\n"
            "not-a-url"
        )
    }
    first = client.post("/api/v1/links/queue", headers=headers, json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["created"] == 2
    assert first.json()["parsed"] == 2

    second = client.post("/api/v1/links/queue", headers=headers, json=payload)
    assert second.status_code == 201
    assert second.json()["created"] == 0
    assert second.json()["updated"] == 2

    queue = client.get("/api/v1/agent/assisted/queue", headers=headers)
    assert queue.status_code == 200
    assert len(queue.json()["items"]) == 2


def test_queue_with_no_links_is_a_no_op(client):
    headers = _auth(client, "links-empty@example.com")
    resp = client.post("/api/v1/links/queue", headers=headers, json={"text": "nothing here"})
    assert resp.status_code == 201
    assert resp.json()["created"] == 0
    assert resp.json()["parsed"] == 0
