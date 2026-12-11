"""Hardening regression tests for the résumé parser (audit fixes D1-D14, I1, I3).

Every document fixture here is a real DOCX/PDF byte stream generated in-process;
the remainder are direct unit tests of ``parse_employment`` /
``compute_total_experience`` / ``parse_education`` / ``_match_heading``.
Each test targets a confirmed audit defect and fails on the pre-fix code.
"""

from __future__ import annotations

import io

from backend.app.services import resume as resume_service
from backend.app.services import resume_parser_v2 as parser
from backend.app.services.resume_parser_v2 import (
    compute_total_experience,
    extract_text,
    parse_education,
    parse_employment,
    parse_resume_bytes_v2,
    parse_resume_text,
)


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------
def _docx_bytes(lines, table_rows=None, after_table=None):
    """DOCX with paragraphs, then an optional table, then more paragraphs."""
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    if table_rows:
        table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r, row in enumerate(table_rows):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
    for line in after_table or []:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _docx_list_style(header_lines, bullets, headings=()):
    """DOCX where bullets use the real Word 'List Bullet' style (no glyph text)."""
    import docx

    doc = docx.Document()
    for line in header_lines:
        doc.add_paragraph(line)
    for heading in headings:
        doc.add_paragraph(heading)
    for bullet in bullets:
        doc.add_paragraph(bullet, style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf_bytes(pages):
    """Minimal valid single/multi-page PDF with extractable Helvetica text."""
    if isinstance(pages, list) and pages and isinstance(pages[0], str):
        pages = [pages]
    objects = []
    page_nums = []
    font_num = 3 + 2 * len(pages)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for i, lines in enumerate(pages):
        page_num = 3 + 2 * i
        content_num = page_num + 1
        page_nums.append(page_num)
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_num} 0 R "
                f"/Resources << /Font << /F1 {font_num} 0 R >> >> >>"
            ).encode()
        )
        parts = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
        for line in lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            parts.append(f"({safe}) Tj T*")
        parts.append("ET")
        stream = "\n".join(parts).encode("cp1252", errors="replace")
        objects.append(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
            + stream + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


HEADER = [
    "Aarav Sharma",
    "Senior Power BI Developer",
    "aarav.sharma@example.com | +91 98765 43210 | Noida, India",
]


def _bullet_count(entry):
    return sum(
        len(entry[key]) for key in ("responsibilities", "achievements", "projects")
    )


# ---------------------------------------------------------------------------
# D1: non-dict entries must never crash duration computation
# ---------------------------------------------------------------------------
def test_d1_duration_skips_non_dict_entries_without_raising():
    entries = [
        "Acme Corp - Data Analyst (2019-2022)",       # legacy list[str] row
        42,                                            # garbage row
        {"company": "Beta", "start_date": "2020-01", "end_date": "2021-01", "is_current": False},
    ]
    result = compute_total_experience(entries, as_of="2024-01")
    assert result["total_months"] == 13
    assert result["uncertain"] is True
    assert result["entries_missing_dates"] == 2


# ---------------------------------------------------------------------------
# D2: invalid year/month input returns None instead of raising
# ---------------------------------------------------------------------------
def test_d2_invalid_dates_never_raise():
    entries = [
        {"start_date": "0000", "end_date": "2022-01", "is_current": False},
        {"start_date": "2020-13", "end_date": "2020-00", "is_current": False},
        {"start_date": None, "end_date": None, "is_current": False},
    ]
    result = compute_total_experience(entries, as_of="0000")
    assert result["uncertain"] is True
    # Invalid "as_of" falls back to the wall clock; a current role still counts.
    current = compute_total_experience(
        [{"start_date": "2020-01", "is_current": True}], as_of="0000"
    )
    assert current["total_months"] > 0


# ---------------------------------------------------------------------------
# D3: month/year ranges written without surrounding spaces
# ---------------------------------------------------------------------------
def test_d3_slash_range_without_spaces_parsed_from_docx():
    data = _docx_bytes(
        HEADER + [
            "EXPERIENCE",
            "Acme Corp | Data Analyst | 01/2019-02/2022",
            "\u2022 Built dashboards",
        ]
    )
    parsed = parse_resume_bytes_v2(data, "docx")
    assert len(parsed["experience"]) == 1
    entry = parsed["experience"][0]
    assert entry["start_date"] == "2019-01"
    assert entry["end_date"] == "2022-02"


def test_d3_slash_range_keeps_second_employer():
    """The unsupported range must not make the whole employer disappear."""
    data = _docx_bytes(
        HEADER + [
            "EXPERIENCE",
            "Acme Corp | Data Analyst | 01/2019-02/2022",
            "\u2022 Automated reports",
            "Beta LLC | Senior Analyst | Jan 2021 - Present",
            "\u2022 Delivered dashboards",
        ]
    )
    parsed = parse_resume_bytes_v2(data, "docx")
    companies = [entry["company"] for entry in parsed["experience"]]
    assert companies == ["Acme Corp", "Beta LLC"]
    assert parsed["experience"][0]["start_date"] == "2019-01"


# ---------------------------------------------------------------------------
# D4: ISO full dates
# ---------------------------------------------------------------------------
def test_d4_iso_full_dates_parsed_from_pdf():
    data = _pdf_bytes(
        HEADER
        + [
            "EXPERIENCE",
            "Acme Corp | Data Analyst | 2019-01-15 - 2022-02-28",
            "\u2022 Automated 40 weekly reports",
        ]
    )
    parsed = parse_resume_bytes_v2(data, "pdf")
    entry = parsed["experience"][0]
    assert entry["start_date"] == "2019-01"
    assert entry["end_date"] == "2022-02"
    assert entry["responsibilities"]


def test_d4_iso_dates_do_not_swallow_range_dates():
    result = parse_employment(
        ["Acme Corp | Data Analyst | 2019-01-15 - 2022-02-28"]
    )
    entry = result["experience"][0]
    assert (entry["start_date"], entry["end_date"]) == ("2019-01", "2022-02")


# ---------------------------------------------------------------------------
# D5: dash bullets and fabricated employers
# ---------------------------------------------------------------------------
def test_d5_en_dash_bullet_is_not_an_employer():
    result = parse_employment(
        [
            "Acme Corp | Data Analyst | Jan 2019 - Present",
            "\u2022 Built dashboards",
            "\u2013 Owned 2020\u20132022 roadmap as Senior Analyst",
            "\u2022 Automated reports",
        ]
    )
    assert len(result["experience"]) == 1
    entry = result["experience"][0]
    assert entry["company"] == "Acme Corp"
    assert _bullet_count(entry) == 3


def test_d5_word_list_bullet_with_year_range_is_not_an_employer():
    data = _docx_bytes(
        HEADER
        + ["EXPERIENCE", "Acme Corp | Data Analyst | Jan 2019 - Present"]
    )
    import docx

    document = docx.Document(io.BytesIO(data))
    for bullet in (
        "Built dashboards for finance",
        "Owned 2020\u20132022 roadmap as Senior Analyst",
        "Automated 40 weekly reports",
    ):
        document.add_paragraph(bullet, style="List Bullet")
    buf = io.BytesIO()
    document.save(buf)
    parsed = parse_resume_bytes_v2(buf.getvalue(), "docx")
    assert len(parsed["experience"]) == 1, parsed["experience"]
    assert _bullet_count(parsed["experience"][0]) == 3


# ---------------------------------------------------------------------------
# D6: DOCX body order (paragraphs and tables interleaved)
# ---------------------------------------------------------------------------
def test_d6_table_followed_by_education_keeps_employers_in_experience():
    data = _docx_bytes(
        HEADER + ["EXPERIENCE"],
        table_rows=[
            ["Contoso Analytics Pvt Ltd", "Senior Power BI Developer", "Mar 2022 - Present"],
            ["Fabrikam Solutions", "Data Analyst", "Jan 2019 - Feb 2022"],
        ],
        after_table=["EDUCATION", "B.Tech in Computer Science, 2012 - 2016"],
    )
    text = extract_text(data, "docx")
    assert text.index("Contoso") < text.index("EDUCATION")
    parsed = parse_resume_bytes_v2(data, "docx")
    assert [entry["company"] for entry in parsed["experience"]] == [
        "Contoso Analytics Pvt Ltd",
        "Fabrikam Solutions",
    ]
    assert len(parsed["education"]) == 1
    assert parsed["education"][0]["start_date"] == "2012"
    assert not any("Contoso" in row.get("school", "") for row in parsed["education"])


# ---------------------------------------------------------------------------
# D7: buffered glyph-less detail lines are flushed, not discarded
# ---------------------------------------------------------------------------
def test_d7_word_list_responsibilities_are_not_dropped_at_next_header():
    data = _docx_list_style(
        HEADER + ["EXPERIENCE", "Acme Corp | Data Analyst | Jan 2018 - Dec 2020"],
        [
            "Reduced cost by 2022 dollars annually",
            "Processed 2018 records per day",
            "Built 2019\u20132021 forecast models",
            "Led migration of 2020 legacy reports",
            "Owned 2020\u20132022 roadmap for the reporting platform",
        ],
    )
    # Append the next employer lineage via a second document pass is awkward;
    # build it in one go instead.
    import docx

    document = docx.Document(io.BytesIO(data))
    document.add_paragraph("Beta LLC | Senior Analyst | Jan 2021 - Present")
    document.add_paragraph("Delivered 2022 dashboards", style="List Bullet")
    buf = io.BytesIO()
    document.save(buf)
    parsed = parse_resume_bytes_v2(buf.getvalue(), "docx")
    assert len(parsed["experience"]) == 2
    first, second = parsed["experience"]
    assert first["company"] == "Acme Corp"
    assert _bullet_count(first) == 5
    assert second["company"] == "Beta LLC"
    assert _bullet_count(second) == 1


# ---------------------------------------------------------------------------
# D8: company names with title vocabulary; location banners are not companies
# ---------------------------------------------------------------------------
def test_d8_company_with_title_word_is_not_a_designation():
    result = parse_employment(
        ["Senior Systems Pvt Ltd", "Power BI Developer", "Mar 2022 - Present"]
    )
    entry = result["experience"][0]
    assert entry["company"] == "Senior Systems Pvt Ltd"
    assert entry["designation"] == "Power BI Developer"


def test_d8_location_banner_never_becomes_company():
    result = parse_employment(
        [
            "Bengaluru, India",
            "Contoso Analytics Pvt Ltd",
            "Senior Power BI Developer | Mar 2022 - Present",
        ]
    )
    entry = result["experience"][0]
    assert entry["company"] == "Contoso Analytics Pvt Ltd"
    assert entry["designation"] == "Senior Power BI Developer"


# ---------------------------------------------------------------------------
# D9: education dates attach to the degree; bullet notes are not schools
# ---------------------------------------------------------------------------
def test_d9_education_date_line_attaches_to_previous_degree():
    rows = parse_education(
        [
            "B.Tech in Computer Science",
            "2012 \u2013 2016",
            "\u2022 First class with distinction",
        ]
    )
    assert len(rows) == 1, rows
    assert rows[0]["degree"] == "B.Tech in Computer Science"
    assert (rows[0]["start_date"], rows[0]["end_date"]) == ("2012", "2016")
    assert rows[0]["school"] == ""


# ---------------------------------------------------------------------------
# D10: bullets before the first header attach to the next opened entry
# ---------------------------------------------------------------------------
def test_d10_orphan_bullets_attach_to_next_entry():
    result = parse_employment(
        ["\u2022 Built dashboards", "Acme Corp | Data Analyst | Jan 2019 - 2022"]
    )
    entry = result["experience"][0]
    assert entry["company"] == "Acme Corp"
    assert entry["responsibilities"] == ["Built dashboards"]


# ---------------------------------------------------------------------------
# D11: trailing dash never survives in a designation
# ---------------------------------------------------------------------------
def test_d11_designation_has_no_trailing_dash():
    result = parse_employment(
        ["Contoso Analytics \u2014 Senior Power BI Developer \u2014 2022-03 to present"]
    )
    entry = result["experience"][0]
    assert entry["company"] == "Contoso Analytics"
    assert entry["designation"] == "Senior Power BI Developer"


# ---------------------------------------------------------------------------
# D12: year-only ranges are not labelled exact_month
# ---------------------------------------------------------------------------
def test_d12_year_only_range_confidence():
    result = parse_employment(["Acme Corp | Data Analyst | 2019 \u2013 2022"])
    entry = result["experience"][0]
    assert (entry["start_date"], entry["end_date"]) == ("2019", "2022")
    assert entry["date_confidence"] == "year_only"


# ---------------------------------------------------------------------------
# D13: a bullet is never duplicated into projects and responsibilities
# ---------------------------------------------------------------------------
def test_d13_project_bullet_not_duplicated_across_fields():
    result = parse_employment(
        [
            "Contoso Analytics | Senior Power BI Developer | 03/2022 - Present",
            "\u2022 Built 12 Power BI dashboards",
        ]
    )
    entry = result["experience"][0]
    assert entry["responsibilities"] == ["Built 12 Power BI dashboards"]
    assert entry["projects"] == []


# ---------------------------------------------------------------------------
# D14: comma-only location keeps the city
# ---------------------------------------------------------------------------
def test_d14_location_not_truncated_to_country():
    result = parse_employment(
        ["Bengaluru, India", "Contoso Analytics Pvt Ltd", "Data Analyst | Jan 2019 - 2022"]
    )
    entry = result["experience"][0]
    assert entry["location"] == "Bengaluru, India"


# ---------------------------------------------------------------------------
# I1: tolerant section headings without merging unrelated sections
# ---------------------------------------------------------------------------
def test_i1_heading_variants_are_recognised():
    assert resume_service._match_heading("EXPERIENCE & PROJECTS")[0] == "experience"
    assert resume_service._match_heading("WORK EXPERIENCE (DETAILS)")[0] == "experience"
    assert resume_service._match_heading("EMPLOYMENT / PROJECTS")[0] == "experience"
    # Unrelated sections still map to their own bucket, not experience.
    assert resume_service._match_heading("SKILLS")[0] == "skills"
    assert resume_service._match_heading("PUBLICATIONS")[0] == "publications"
    assert resume_service._match_heading("EDUCATION & CERTIFICATIONS")[0] == "education"
    assert resume_service._match_heading("TOTALLY UNKNOWN HEADING")[0] is None


def test_i1_experience_and_projects_heading_yields_experience():
    text = "\n".join(
        [
            "Aarav Sharma",
            "EXPERIENCE & PROJECTS",
            "Contoso Analytics Pvt Ltd | Senior Power BI Developer | Jan 2019 - Present",
            "\u2022 Built dashboards",
            "EDUCATION",
            "B.Tech in Computer Science, 2012 - 2016",
        ]
    )
    parsed = parse_resume_text(text)
    assert len(parsed["experience"]) == 1
    assert parsed["experience"][0]["company"] == "Contoso Analytics Pvt Ltd"
    assert len(parsed["education"]) == 1


# ---------------------------------------------------------------------------
# I3: parser exceptions surface; fallback never emits list[str] experience
# ---------------------------------------------------------------------------
def test_i3_parser_exception_is_not_swallowed(monkeypatch):
    def boom(_text):
        raise RuntimeError("parser exploded")

    monkeypatch.setattr(parser, "parse_resume_text", boom)
    text = "Aarav Sharma\nSKILLS\nPower BI"
    try:
        resume_service.parse_resume_bytes(text.encode("utf-8"), "txt")
    except RuntimeError:
        pass
    else:  # pragma: no cover - pre-fix path
        raise AssertionError("parser failure was silently swallowed")


def test_i3_fallback_sections_use_structured_experience():
    sections = resume_service._extract_sections(
        "EXPERIENCE\nContoso Analytics | Data Analyst | Jan 2019 - 2022\n\u2022 Built dashboards"
    )
    assert isinstance(sections["experience"], list)
    assert sections["experience"]
    assert all(isinstance(item, dict) for item in sections["experience"])
