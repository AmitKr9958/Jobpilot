"""Resume/employment parsing regression tests with real PDF and DOCX fixtures."""

from __future__ import annotations

import io
import json

import pytest

from backend.app.services.resume_parser_v2 import parse_resume_bytes_v2 as parse_resume_bytes
from backend.app.services.resume_parser_v2 import (
    compute_total_experience,
    parse_employment,
    parse_resume_text,
)


def _docx_bytes(lines):
    import docx

    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf_bytes(lines):
    """Build a minimal text PDF without third-party PDF writers."""
    escaped = []
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        escaped.append(safe)
    content_lines = ["BT", "/F1 11 Tf", "72 740 Td", "14 TL"]
    for line in escaped:
        content_lines.append(f"({line}) Tj T*")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1", errors="replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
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
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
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
