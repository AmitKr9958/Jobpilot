"""Real-document résumé parsing regression tests (3.5.0).

Every case here builds a genuine PDF or DOCX byte stream and runs the real
extractor â€” no mocking. These lock in the behaviours that were broken: multi-line
employment headers, title-first ordering, DOCX table rows, multi-page documents,
mixed date formats, bullet glyphs, and section separation.
"""

from __future__ import annotations

import io

import pytest

from backend.app.services.resume_parser_v2 import (
    compute_total_experience,
    extract_text,
    parse_employment,
    parse_resume_bytes_v2 as parse_resume_bytes,
    parse_resume_text,
)


# ---------------------------------------------------------------------------
# Fixture builders (real documents)
# ---------------------------------------------------------------------------
def _docx_bytes(lines, table_rows=None):
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    if table_rows:
        table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r, row in enumerate(table_rows):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf_bytes(pages):
    """Build a real multi-page text PDF without a third-party writer."""
    if isinstance(pages, str):
        pages = [[pages]]
    if pages and isinstance(pages[0], str):
        pages = [pages]

    objects = []  # (index -> bytes) built after we know object numbering
    page_obj_nums = []
    content_obj_nums = []
    font_obj_num = 3 + 2 * len(pages)

    body = bytearray()
    body.extend(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(bytes(body))
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for i, lines in enumerate(pages):
        page_num = 3 + 2 * i
        content_num = page_num + 1
        page_obj_nums.append(page_num)
        content_obj_nums.append(content_num)
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_num} 0 R "
                f"/Resources << /Font << /F1 {font_obj_num} 0 R >> >> >>"
            ).encode()
        )
        parts = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
        for line in lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            parts.append(f"({safe}) Tj T*")
        parts.append("ET")
        stream = "\n".join(parts).encode("latin-1", errors="replace")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode())
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


RESUME_LINES = [
    "Aarav Sharma",
    "Senior Power BI Developer | Noida, India",
    "aarav.sharma@example.com | +91 98765 43210",
    "SUMMARY",
    "BI engineer with experience in Power BI and data platforms.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd - Senior Power BI Developer - 2022-03 to 2026-05",
    "- Built Power BI semantic models using DAX and Power Query.",
    "- Reduced dashboard load time by 35%.",
    "Northwind Data Solutions - BI Developer - Jan 2019 to Feb 2022",
    "- Developed SQL pipelines and Python ETL jobs.",
    "- Created Tableau dashboards for finance teams.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2013 to 2017",
    "CERTIFICATIONS",
    "Microsoft Certified: Power BI Data Analyst Associate",
    "SKILLS",
    "Power BI, DAX, Power Query, SQL, Python, Microsoft Fabric",
]


# ---------------------------------------------------------------------------
# Original regression guarantees (kept)
# ---------------------------------------------------------------------------
def test_docx_employment_extraction_multiple_jobs():
    parsed = parse_resume_bytes(_docx_bytes(RESUME_LINES), "docx")
    assert parsed["full_name"] == "Aarav Sharma"
    assert len(parsed["experience"]) == 2
    first, second = parsed["experience"]
    assert first["company"] == "Contoso Analytics Pvt Ltd"
    assert first["designation"] == "Senior Power BI Developer"
    assert first["start_date"] == "2022-03"
    assert first["end_date"] == "2026-05"
    assert first["is_current"] is False
    assert "DAX" in " ".join(first["technologies"])
    assert "35%" in first["metrics"]
    assert second["company"] == "Northwind Data Solutions"
    assert second["start_date"] == "2019-01"
    assert second["end_date"] == "2022-02"
    assert "SQL" in second["technologies"]


def test_pdf_employment_extraction_multiple_jobs():
    parsed = parse_resume_bytes(_pdf_bytes(RESUME_LINES), "pdf")
    assert parsed["full_name"] == "Aarav Sharma"
    assert len(parsed["experience"]) == 2
    assert parsed["experience"][0]["company"] == "Contoso Analytics Pvt Ltd"
    assert parsed["experience"][0]["start_date"] == "2022-03"
    assert parsed["experience"][1]["company"] == "Northwind Data Solutions"
    assert parsed["education"][0]["degree"] == "B.Tech in Computer Science"


def test_current_employment_and_duration_calculation():
    result = parse_employment(
        [
            "Contoso Analytics - Senior Power BI Developer - Mar 2022 to Present",
            "Northwind Data Solutions - BI Developer - Jan 2019 to Feb 2022",
        ]
    )
    assert result["experience"][0]["is_current"] is True
    assert result["experience"][0]["end_date"] is None
    duration = compute_total_experience(result["experience"], as_of="2026-05")
    assert duration["total_months"] >= 80
    assert duration["summary"].startswith("6 years") or duration["total_years"] >= 6


def test_overlapping_experience_not_double_counted():
    result = parse_employment(
        [
            "Alpha Corp - Engineer - 2020-01 to 2022-12",
            "Beta Ltd - Consultant - 2021-01 to 2023-12",
        ]
    )
    duration = compute_total_experience(result["experience"], as_of="2023-12")
    assert duration["total_months"] == 48


def test_sections_not_mixed_with_education():
    parsed = parse_resume_text("\n".join(RESUME_LINES))
    assert all("B.Tech" not in exp.get("designation", "") for exp in parsed["experience"])
    assert parsed["education"] and parsed["education"][0]["school"].startswith("Delhi Technological")
    assert parsed["certifications"]


# ---------------------------------------------------------------------------
# New: real-world layout handling
# ---------------------------------------------------------------------------
MULTILINE_LINES = [
    "Aarav Sharma",
    "Senior Power BI Developer | Noida, India",
    "aarav.sharma@example.com | +91 98765 43210",
    "SUMMARY",
    "BI engineer with 7 years of experience delivering Power BI platforms.",
    "WORK EXPERIENCE",
    "Contoso Analytics Pvt Ltd",
    "Senior Power BI Developer | Mar 2022 - Present",
    "Noida, India",
    "- Built Power BI semantic models using DAX and Power Query.",
    "- Reduced dashboard load time by 35%.",
    "Northwind Data Solutions",
    "BI Developer | Jan 2019 to Feb 2022",
    "- Developed SQL pipelines and Python ETL jobs.",
    "EDUCATION",
    "Delhi Technological University - B.Tech in Computer Science - 2013 to 2017",
]


def test_multiline_headers_split_into_separate_employers():
    """Company on one line, title + dates on the next must give two jobs."""
    parsed = parse_resume_text("\n".join(MULTILINE_LINES))
    assert len(parsed["experience"]) == 2, parsed["experience"]
    first, second = parsed["experience"]
    assert first["company"] == "Contoso Analytics Pvt Ltd"
    assert first["designation"] == "Senior Power BI Developer"
    assert first["start_date"] == "2022-03"
    assert first["is_current"] is True
    assert first["location"] == "Noida, India"
    assert second["company"] == "Northwind Data Solutions"
    assert second["designation"] == "BI Developer"
    assert second["start_date"] == "2019-01"
    assert second["end_date"] == "2022-02"


def test_title_first_ordering_is_detected():
    """'Title | Company' must not be reported as company=title."""
    result = parse_employment(
        ["Senior Power BI Developer | Contoso Analytics | Mar 2022 - Present"]
    )
    entry = result["experience"][0]
    assert entry["designation"] == "Senior Power BI Developer"
    assert entry["company"] == "Contoso Analytics"


def test_company_first_ordering_is_detected():
    result = parse_employment(
        ["Contoso Analytics | Senior Power BI Developer | Mar 2022 - Present"]
    )
    entry = result["experience"][0]
    assert entry["company"] == "Contoso Analytics"
    assert entry["designation"] == "Senior Power BI Developer"


def test_docx_table_rows_become_separate_jobs():
    """Resumes formatted as tables must still split per employer."""
    table_rows = [
        ["Contoso Analytics Pvt Ltd", "Senior Power BI Developer", "Mar 2022 - Present"],
        ["Northwind Data Solutions", "BI Developer", "Jan 2019 - Feb 2022"],
        ["Adventure Works", "Data Analyst", "Jun 2016 - Dec 2018"],
    ]
    data = _docx_bytes(
        ["Aarav Sharma", "aarav.sharma@example.com", "WORK EXPERIENCE"],
        table_rows=table_rows,
    )
    parsed = parse_resume_bytes(data, "docx")
    companies = [e["company"] for e in parsed["experience"]]
    assert "Contoso Analytics Pvt Ltd" in " ".join(companies)
    assert "Adventure Works" in " ".join(companies)
    assert len(parsed["experience"]) >= 2


def test_multipage_pdf_keeps_all_employers():
    """Employment spanning a page break must not lose entries."""
    page1 = [
        "Aarav Sharma",
        "aarav.sharma@example.com",
        "WORK EXPERIENCE",
        "Contoso Analytics Pvt Ltd",
        "Senior Power BI Developer | Mar 2022 - Present",
        "- Built semantic models with DAX.",
    ]
    page2 = [
        "Northwind Data Solutions",
        "BI Developer | Jan 2019 to Feb 2022",
        "- Developed SQL pipelines.",
        "Adventure Works",
        "Data Analyst | Jun 2016 - Dec 2018",
        "- Automated monthly reporting in Excel.",
        "EDUCATION",
        "Delhi Technological University - B.Tech in Computer Science - 2013 to 2017",
    ]
    data = _pdf_bytes([page1, page2])
    text = extract_text(data, "pdf")
    assert "Contoso" in text and "Northwind" in text
    parsed = parse_resume_bytes(data, "pdf")
    companies = " ".join(e["company"] for e in parsed["experience"])
    assert "Contoso" in companies
    assert "Northwind" in companies
    assert len(parsed["experience"]) >= 2


def test_mixed_date_formats_normalized():
    result = parse_employment(
        [
            "Contoso Analytics - Senior Power BI Developer - Mar 2022 - Present",
            "Northwind Data Solutions - BI Developer - 01/2019 - 12/2021",
            "Adventure Works - Data Analyst - 2015 to 2018",
        ]
    )
    entries = result["experience"]
    assert len(entries) == 3
    assert entries[0]["start_date"] == "2022-03"
    assert entries[0]["is_current"] is True
    assert entries[1]["start_date"] == "2019-01"
    assert entries[1]["end_date"] == "2021-12"
    assert entries[2]["start_date"] == "2015"
    assert entries[2]["end_date"] == "2018"


def test_awards_languages_publications_extracted():
    text = "\n".join(
        [
            "Aarav Sharma",
            "aarav.sharma@example.com",
            "AWARDS",
            "- Employee of the Year 2021",
            "LANGUAGES",
            "English, Hindi, Marathi",
            "PUBLICATIONS",
            "- Sharma, A. (2021). Scaling Power BI semantic models. Data Journal.",
            "SKILLS",
            "Power BI, DAX, SQL",
        ]
    )
    parsed = parse_resume_text(text)
    assert parsed["awards"], parsed
    assert any("Employee of the Year" in a for a in parsed["awards"])
    assert parsed["languages"], parsed
    assert any("English" in lang for lang in parsed["languages"])
    assert parsed["publications"], parsed
    assert any("Data Journal" in p for p in parsed["publications"])
    # The skills section must not leak into the publications list.
    assert not any(p.strip() == "Power BI, DAX, SQL" for p in parsed["publications"])


def test_bullet_glyphs_do_not_become_job_headers():
    """Real bullet characters must never be parsed as an employer."""
    lines = [
        "WORK EXPERIENCE",
        "Contoso Analytics - Senior Power BI Developer - Mar 2022 - Present",
        "\u2022 Built semantic models with DAX.",
        "\u25cf Reduced load time by 35%.",
        "\uf0b7 Automated reporting.",
        "\u2013 Mentored two analysts.",
        "\u00b7 Partnered with finance.",
    ]
    result = parse_employment(lines)
    assert len(result["experience"]) == 1
    entry = result["experience"][0]
    assert entry["company"] == "Contoso Analytics"
    # All four bullet variants must land as detail on the same employer.
    joined = " ".join(entry["responsibilities"] + entry["achievements"] + entry["projects"])
    assert "semantic models" in joined
    assert "load time" in joined


def test_education_dates_never_become_employment():
    text = "\n".join(
        [
            "Aarav Sharma",
            "EDUCATION",
            "Delhi Technological University - B.Tech in Computer Science - 2013 to 2017",
            "WORK EXPERIENCE",
            "Contoso Analytics - Senior Power BI Developer - Mar 2022 - Present",
        ]
    )
    parsed = parse_resume_text(text)
    assert len(parsed["experience"]) == 1
    assert parsed["experience"][0]["company"] == "Contoso Analytics"
    assert parsed["education"][0]["school"].startswith("Delhi Technological")


def test_missing_data_is_none_not_invented():
    """A job with no dates must report None, never a guessed date."""
    result = parse_employment(["Contoso Analytics - Senior Power BI Developer"])
    entry = result["experience"][0]
    assert entry["start_date"] is None
    assert entry["end_date"] is None
    assert entry["company"] == "Contoso Analytics"
    assert entry["designation"] == "Senior Power BI Developer"


def test_duration_reports_uncertainty_for_missing_dates():
    entries = [
        {"company": "A", "start_date": None, "end_date": None, "is_current": False},
        {"company": "B", "start_date": "2020-01", "end_date": "2021-01", "is_current": False},
    ]
    duration = compute_total_experience(entries, as_of="2024-01")
    assert duration["uncertain"] is True
    assert duration["total_months"] == 13
    assert duration["entries_missing_dates"] == 1
    assert duration["calculation"]


def test_technologies_and_metrics_collected_per_employer():
    result = parse_employment(
        [
            "Contoso Analytics - Senior Power BI Developer - Mar 2022 - Present",
            "- Built Power BI dashboards with DAX, cutting report time by 40%.",
            "Northwind Data Solutions - BI Developer - Jan 2019 - Feb 2022",
            "- Wrote Python and SQL pipelines saving $120K annually.",
        ]
    )
    first, second = result["experience"]
    assert "DAX" in first["technologies"]
    assert "40%" in first["metrics"]
    assert "Python" in second["technologies"]
    assert "SQL" in second["technologies"]
    # Metrics must not bleed across employers.
    assert "40%" not in second["metrics"]
