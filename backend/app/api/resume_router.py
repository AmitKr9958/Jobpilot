"""Resume upload, encrypted storage, in-memory parsing and AI tailoring routes."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from pathlib import Path
from typing import List
import zipfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..config import settings
from ..core import dependency
from ..core.encryption import (
    EncryptionError,
    decrypt_resume_bytes,
    encrypt_resume_bytes,
    is_encrypted_resume,
)
from ..db.session import get_db
from ..services.resume import parse_resume_bytes, resume_create

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Resumes"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DOCX_ENTRIES = 200
MAX_DOCX_ENTRY_BYTES = 10 * 1024 * 1024
MAX_DOCX_TOTAL_BYTES = 25 * 1024 * 1024
_ALLOWED = {"pdf", "docx", "txt"}
_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}
_ACCEPTED_CONTENT_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    "txt": {"text/plain", "application/octet-stream"},
}


def _owned_resume(db: Session, user_id: int, resume_id: int) -> models.Resume:
    resume = (
        db.query(models.Resume)
        .filter(
            models.Resume.id == resume_id,
            models.Resume.user_id == user_id,
            models.Resume.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if resume is None:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


def _safe_artifact_path(relative_path: str, user_id: int) -> Path:
    root = settings.artifacts_path.resolve()
    candidate = (root / relative_path).resolve()
    user_root = (root / "resumes" / str(user_id)).resolve()
    if user_root not in candidate.parents or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Resume file not found")
    return candidate


def _validate_magic(data: bytes, ext: str) -> None:
    if ext == "pdf" and not data.lstrip().startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="File content is not a valid PDF")
    if ext == "docx":
        if not data.startswith(b"PK"):
            raise HTTPException(status_code=400, detail="File content is not a valid DOCX")
        try:
            import io

            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                infos = archive.infolist()
                if len(infos) > MAX_DOCX_ENTRIES:
                    raise HTTPException(status_code=400, detail="DOCX archive has too many entries")
                total_uncompressed = 0
                names: set[str] = set()
                for info in infos:
                    if info.file_size > MAX_DOCX_ENTRY_BYTES:
                        raise HTTPException(status_code=400, detail="DOCX entry exceeds size limit")
                    names.add(info.filename)
                    lower_name = info.filename.lower()
                    chunks: list[bytes] = []
                    entry_bytes = 0
                    with archive.open(info) as member:
                        while True:
                            chunk = member.read(65_536)
                            if not chunk:
                                break
                            entry_bytes += len(chunk)
                            total_uncompressed += len(chunk)
                            if entry_bytes > MAX_DOCX_ENTRY_BYTES:
                                raise HTTPException(status_code=400, detail="DOCX entry exceeds size limit")
                            if total_uncompressed > MAX_DOCX_TOTAL_BYTES:
                                raise HTTPException(status_code=400, detail="DOCX expanded size exceeds limit")
                            if lower_name.endswith(".xml") or lower_name.endswith(".rels"):
                                chunks.append(chunk)
                    if chunks:
                        raw_xml = b"".join(chunks)
                        if b"\x00<\x00!" in raw_xml or b"<\x00!\x00" in raw_xml:
                            raise HTTPException(status_code=400, detail="DOCX XML contains disallowed entity declarations")
                        decoded = ""
                        for enc in ("utf-8-sig", "utf-16", "utf-16-be", "utf-16-le", "latin-1"):
                            try:
                                decoded = raw_xml.decode(enc)
                                if "<!doctype" in decoded.lower() or "<!entity" in decoded.lower():
                                    raise HTTPException(status_code=400, detail="DOCX XML contains disallowed entity declarations")
                            except UnicodeDecodeError:
                                continue
                if "word/document.xml" not in names:
                    raise HTTPException(status_code=400, detail="DOCX is missing document.xml")
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="File content is not a valid DOCX") from None
    if ext == "txt":
        if b"\x00" in data:
            raise HTTPException(status_code=400, detail="Text resume contains binary data")
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="Text resume must be UTF-8") from None


def _write_encrypted_atomic(absolute_dir: Path, absolute_path: Path, encrypted_bytes: bytes) -> None:
    absolute_dir.mkdir(parents=True, exist_ok=True)
    try:
        absolute_dir.chmod(0o700)
    except OSError:
        pass
    tmp_path = absolute_dir / f".{absolute_path.name}.{uuid.uuid4().hex}.tmp"
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
        fd = os.open(str(tmp_path), flags, 0o600)
        try:
            view = memoryview(encrypted_bytes)
            written = 0
            while written < len(encrypted_bytes):
                written += os.write(fd, view[written:])
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            tmp_path.chmod(0o600)
        except OSError:
            pass
        os.replace(tmp_path, absolute_path)
        try:
            absolute_path.chmod(0o600)
        except OSError:
            pass
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


@router.get("", response_model=schemas.Paginated[schemas.ResumeRead])
def list_resumes(
    is_master: bool = True,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    items = services.resume_list_by_user(db, current["user"].id, is_master=is_master)
    return {
        "total": len(items),
        "page": 1,
        "page_size": 50,
        "items": [schemas.ResumeRead.model_validate(r) for r in items],
    }


@router.post("", response_model=schemas.ResumeRead, status_code=status.HTTP_201_CREATED)
def create_resume(
    payload: schemas.ResumeCreate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    resume = resume_create(db, current["user"].id, payload)
    db.commit()
    db.refresh(resume)
    return resume


@router.post("/upload", response_model=schemas.ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    file: UploadFile = File(...),
    title: str = Form("Uploaded Resume"),
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Validate, AES-256-GCM encrypt at rest, and parse a PDF/DOCX/TXT resume."""
    filename = Path(file.filename or "").name
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in _ALLOWED:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {sorted(_ALLOWED)}",
        )

    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    if content_type and content_type not in _ACCEPTED_CONTENT_TYPES[ext]:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported MIME type {content_type!r} for .{ext} upload",
        )

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Resume exceeds the 10 MB limit")
    _validate_magic(data, ext)

    user_id = current["user"].id
    encrypted_blob = encrypt_resume_bytes(data, user_id)

    relative_dir = Path("resumes") / str(user_id)
    absolute_dir = (settings.artifacts_path / relative_dir).resolve()
    stored_name = f"{uuid.uuid4().hex}.{ext}.enc"
    absolute_path = absolute_dir / stored_name
    _write_encrypted_atomic(absolute_dir, absolute_path, encrypted_blob)
    relative_path = str(relative_dir / stored_name)

    try:
        parsed = await asyncio.to_thread(parse_resume_bytes, data, ext)
        section_wc = len((parsed.get("summary") or "").split()) + sum(
            len(str(item).split())
            for key in ("experience", "education", "certifications")
            for item in (parsed.get(key) or [])
        ) + sum(
            len(str(skill).split())
            for skill in (parsed.get("skills") or [])
        )
        word_count = max(section_wc, int(parsed.get("raw_word_count") or 0))

        resume = resume_create(
            db,
            user_id,
            schemas.ResumeCreate(
                title=(title or "Uploaded Resume")[:255],
                file_path=relative_path,
                file_type=ext,
            ),
        )
        resume.mime_type = _MIME[ext]
        resume.word_count = word_count
        resume.status = "ready"
        db.add(resume)
        db.flush()

        section_values = {
            "summary": parsed.get("summary") or "",
            "skills": json.dumps(parsed.get("skills") or []),
            "experience": json.dumps(parsed.get("experience") or []),
            "education": json.dumps(parsed.get("education") or []),
            "certifications": json.dumps(parsed.get("certifications") or []),
            "projects": json.dumps(parsed.get("projects") or []),
            "awards": json.dumps(parsed.get("awards") or []),
            "languages": json.dumps(parsed.get("languages") or []),
            "publications": json.dumps(parsed.get("publications") or []),
        }
        for index, (section_type, content) in enumerate(section_values.items()):
            if content and content != "[]":
                db.add(
                    models.ResumeSection(
                        resume_id=resume.id,
                        section_type=section_type,
                        title=section_type.replace("_", " ").title(),
                        content=content,
                        order_index=index,
                    )
                )

        profile = services.user.profile_get_by_user(db, user_id)
        if profile is None and parsed.get("full_name"):
            profile = models.UserProfile(
                user_id=user_id, full_name=str(parsed["full_name"])[:255]
            )
            db.add(profile)
        if profile is not None:
            for field in ("full_name", "email", "phone", "headline"):
                value = parsed.get(field)
                if value:
                    setattr(profile, field, str(value)[:255] if field != "email" else str(value)[:320])
            if parsed.get("summary"):
                profile.bio_summary = str(parsed["summary"])[:5000]

        db.commit()
        db.refresh(resume)
        return resume
    except HTTPException:
        db.rollback()
        absolute_path.unlink(missing_ok=True)
        raise
    except Exception:
        db.rollback()
        absolute_path.unlink(missing_ok=True)
        logger.exception("Resume upload/parse failed")
        raise HTTPException(status_code=422, detail="Resume could not be parsed") from None


@router.get("/{r_id}", response_model=schemas.ResumeRead)
def get_resume(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    return _owned_resume(db, current["user"].id, r_id)


@router.get("/{r_id}/sections")
def get_resume_sections(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Return heuristic-extracted sections for an owned resume."""
    _owned_resume(db, current["user"].id, r_id)
    rows = (
        db.query(models.ResumeSection)
        .filter(
            models.ResumeSection.resume_id == r_id,
            models.ResumeSection.is_deleted != True,  # noqa: E712
        )
        .order_by(models.ResumeSection.order_index)
        .all()
    )
    sections = []
    structured: dict = {}
    for row in rows:
        try:
            parsed_value = json.loads(row.content)
        except (TypeError, json.JSONDecodeError):
            parsed_value = row.content
        sections.append(
            {
                "id": row.id,
                "section_type": row.section_type,
                "title": row.title,
                "content": parsed_value,
                "source": "heuristic_extraction",
            }
        )
        structured[row.section_type] = parsed_value

    # The review UI consumes a keyed structure, so compute the non-overlapping
    # experience summary here too. Older API consumers keep using `sections`.
    experience_entries = structured.get("experience")
    if isinstance(experience_entries, list) and experience_entries:
        from ..services.resume_parser_v2 import compute_total_experience

        # Legacy rows (pre-3.5.0) stored experience as a list of strings. The
        # parser now tolerates that shape, but normalise it here as well so a
        # stale row can never crash the review UI with an AttributeError.
        if not all(isinstance(entry, dict) for entry in experience_entries):
            structured["experience_shape"] = "legacy_unstructured"
        structured["total_experience"] = compute_total_experience(experience_entries)

    return {
        "resume_id": r_id,
        "extraction_method": "heuristic_v2",
        "sections": sections,
        "structured": structured,
        "total_experience": structured.get("total_experience"),
    }


@router.get("/{r_id}/compare/{other_id}")
def compare_resumes(
    r_id: int,
    other_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Structured side-by-side diff with factual-consistency warnings.

    Both résumés must belong to the caller. The comparison never modifies either
    document and never auto-accepts a generated change.
    """
    _owned_resume(db, current["user"].id, r_id)
    _owned_resume(db, current["user"].id, other_id)
    return services.resume_compare.compare_resumes(db, current["user"].id, r_id, other_id)


@router.get("/{r_id}/compare-version/{v_id}")
def compare_resume_with_version(
    r_id: int,
    v_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Compare the master résumé with one of its tailored versions.

    This is what makes "original versus tailored" review possible: the tailored
    output is stored as a ``resume_versions`` row (not a second résumé), so the
    plain résumé-to-résumé diff could never reach it. Warnings are advisory and
    the original document is never modified.
    """
    _owned_resume(db, current["user"].id, r_id)
    version = (
        db.query(models.ResumeVersion)
        .filter(
            models.ResumeVersion.id == v_id,
            models.ResumeVersion.resume_id == r_id,
            models.ResumeVersion.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Résumé version not found")
    return services.resume_compare.compare_resume_to_version(
        db, current["user"].id, r_id, version
    )


def _upsert_section(db: Session, resume_id: int, section_type: str, content: str, order_index: int) -> None:
    """Insert or update the single row for (resume_id, section_type).

    ``resume_sections`` has a UNIQUE(resume_id, section_type) constraint, so
    sections are updated in place rather than soft-deleted and re-inserted.
    """
    existing = (
        db.query(models.ResumeSection)
        .filter(
            models.ResumeSection.resume_id == resume_id,
            models.ResumeSection.section_type == section_type,
        )
        .first()
    )
    if existing is None:
        db.add(
            models.ResumeSection(
                resume_id=resume_id,
                section_type=section_type,
                title=section_type.replace("_", " ").title(),
                content=content,
                order_index=order_index,
                is_active=True,
            )
        )
        return
    existing.content = content
    existing.order_index = order_index
    existing.is_active = True
    existing.is_deleted = False
    existing.deleted_at = None


def _retire_section(db: Session, resume_id: int, section_type: str) -> None:
    """Soft-delete a parser-owned section the latest extraction no longer produces."""
    existing = (
        db.query(models.ResumeSection)
        .filter(
            models.ResumeSection.resume_id == resume_id,
            models.ResumeSection.section_type == section_type,
            models.ResumeSection.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if existing is None:
        return
    existing.is_active = False
    if hasattr(existing, "soft_delete"):
        existing.soft_delete()
    else:  # pragma: no cover - defensive for older schema snapshots
        existing.is_deleted = True


def _validate_ym(value, label: str) -> str:
    """Validate a user-supplied YYYY or YYYY-MM date.

    The previous regex accepted ``0000``, ``9999``, ``2020-00`` and ``2020-13``;
    those values later reach ``date()`` construction in the experience summary
    and produced HTTP 500 on the next page load.
    """
    text = str(value).strip()
    if not re.fullmatch(r"\d{4}(-\d{2})?", text):
        raise HTTPException(
            status_code=422, detail=f"{label} must be YYYY or YYYY-MM (or empty)"
        )
    year = int(text[:4])
    if not 1900 <= year <= 2100:
        raise HTTPException(
            status_code=422, detail=f"{label} year must be between 1900 and 2100"
        )
    if len(text) == 7:
        month = int(text[5:7])
        if not 1 <= month <= 12:
            raise HTTPException(status_code=422, detail=f"{label} month must be 01-12")
    return text


@router.post("/{r_id}/reparse")
async def reparse_resume(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Re-run extraction on the stored original and replace the parsed sections.

    The uploaded original is only ever read, never rewritten or deleted, so a
    user can re-parse as often as they like without losing their document.
    """
    user_id = current["user"].id
    resume = _owned_resume(db, user_id, r_id)
    file_type = (resume.file_type or "").lower()
    if file_type not in _ALLOWED:
        raise HTTPException(status_code=422, detail="This resume has no re-parsable source file")
    path = _safe_artifact_path(resume.file_path, user_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="The stored original is no longer available")
    raw = path.read_bytes()
    if is_encrypted_resume(raw):
        try:
            plaintext = decrypt_resume_bytes(raw, user_id)
        except EncryptionError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored resume could not be decrypted",
            ) from None
    else:
        plaintext = raw

    try:
        parsed = await asyncio.to_thread(parse_resume_bytes, plaintext, file_type)
    except Exception:
        logger.warning("Resume re-parse failed")
        raise HTTPException(status_code=422, detail="The document could not be re-parsed") from None

    section_values = {
        "summary": parsed.get("summary") or "",
        "skills": json.dumps(parsed.get("skills") or []),
        "experience": json.dumps(parsed.get("experience") or []),
        "education": json.dumps(parsed.get("education") or []),
        "certifications": json.dumps(parsed.get("certifications") or []),
        "awards": json.dumps(parsed.get("awards") or []),
        "languages": json.dumps(parsed.get("languages") or []),
        "publications": json.dumps(parsed.get("publications") or []),
    }
    # Replace only the sections this parser owns, and remove the ones that are
    # no longer produced by the new extraction. Otherwise a stale section (for
    # example an old `awards` list) silently survives a re-parse and the review
    # UI shows data the document no longer contains.
    for index, (section_type, content) in enumerate(section_values.items()):
        if content and content != "[]":
            _upsert_section(db, r_id, section_type, content, index)
        else:
            _retire_section(db, r_id, section_type)
    db.commit()

    return {
        "resume_id": r_id,
        "experience_count": len(parsed.get("experience") or []),
        "extraction_method": parsed.get("extraction_method"),
        "total_experience": parsed.get("total_experience"),
        "sections": {
            "summary": parsed.get("summary") or "",
            "skills": parsed.get("skills") or [],
            "experience": parsed.get("experience") or [],
            "education": parsed.get("education") or [],
            "certifications": parsed.get("certifications") or [],
            "awards": parsed.get("awards") or [],
            "languages": parsed.get("languages") or [],
            "publications": parsed.get("publications") or [],
        },
    }


@router.put("/{r_id}/sections/experience")
def update_experience_section(
    r_id: int,
    payload: dict,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Persist user corrections to the extracted employment history.

    Only the parsed `experience` section is replaced; the uploaded document and
    every other section stay untouched.
    """
    _owned_resume(db, current["user"].id, r_id)
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise HTTPException(status_code=422, detail="Body must be {\"entries\": [...]}")
    if len(entries) > 60:
        raise HTTPException(status_code=422, detail="Too many employment entries")

    cleaned: List[dict] = []
    for raw in entries:
        if not isinstance(raw, dict):
            raise HTTPException(status_code=422, detail="Each entry must be an object")
        company = str(raw.get("company") or "").strip()
        designation = str(raw.get("designation") or "").strip()
        if not company and not designation:
            raise HTTPException(
                status_code=422, detail="Every entry needs a company or a designation"
            )

        def _list_of(key: str) -> List[str]:
            value = raw.get(key)
            if isinstance(value, list):
                return [str(v).strip() for v in value if str(v).strip()][:50]
            if isinstance(value, str) and value.strip():
                return [line.strip() for line in value.splitlines() if line.strip()][:50]
            return []

        start = raw.get("start_date") or None
        end = raw.get("end_date") or None
        start = _validate_ym(start, "start_date") if start else None
        end = _validate_ym(end, "end_date") if end else None
        cleaned.append(
            {
                "company": company[:255],
                "designation": designation[:255],
                "start_date": str(start) if start else None,
                "end_date": None if raw.get("is_current") else (str(end) if end else None),
                "is_current": bool(raw.get("is_current")),
                "date_confidence": str(raw.get("date_confidence") or "manual")[:32],
                "location": str(raw.get("location") or "")[:255],
                "responsibilities": _list_of("responsibilities"),
                "achievements": _list_of("achievements"),
                "technologies": _list_of("technologies"),
                "projects": _list_of("projects"),
                "metrics": _list_of("metrics"),
            }
        )

    _upsert_section(db, r_id, "experience", json.dumps(cleaned), 2)
    synced = _sync_experience_to_profile(db, current["user"].id, cleaned)
    db.commit()
    return {
        "resume_id": r_id,
        "experience": cleaned,
        "experience_count": len(cleaned),
        "profile_roles_synced": synced,
    }


def _ym_to_date(value: Optional[str], *, end_of_month: bool = False):
    """Convert a ``YYYY``/``YYYY-MM`` string into a real date (first of month)."""
    from datetime import date

    if not value:
        return None
    text = str(value).strip()
    try:
        if len(text) == 4:
            return date(int(text), 12 if end_of_month else 1, 31 if end_of_month else 1)
        year, month = text[:7].split("-")
        return date(int(year), int(month), 1)
    except (ValueError, TypeError):
        return None


def _sync_experience_to_profile(db: Session, user_id: int, entries: List[dict]) -> int:
    """Mirror corrected résumé employment into the candidate profile.

    The Profile tab, the completion indicator, matching and résumé generation all
    read ``work_experience``; the review UI writes ``resume_sections``. Without
    this sync a user would "save" employment history in résumé review and never
    see it on their profile. Rows are upserted (company/designation/dates key),
    never deleted, so profile-only entries are preserved.
    """
    from ..services import work_experience as we

    synced = 0
    for entry in entries:
        company = (entry.get("company") or "").strip()
        designation = (entry.get("designation") or "").strip()
        # The profile row requires both fields. Never invent "Unknown" to force
        # a match: an incomplete résumé entry is simply not mirrored.
        if not company or not designation:
            continue
        try:
            payload = schemas.WorkExperienceCreate(
                company=company,
                designation=designation,
                location=(entry.get("location") or None),
                start_date=_ym_to_date(entry.get("start_date")),
                end_date=None if entry.get("is_current") else _ym_to_date(entry.get("end_date")),
                current=bool(entry.get("is_current")),
                responsibilities="\n".join(entry.get("responsibilities") or []) or None,
                achievements="\n".join(entry.get("achievements") or []) or None,
                description=None,
            )
        except Exception:  # noqa: BLE001 - never fail the résumé save on a profile sync
            logger.warning("Could not map résumé employment entry into the profile")
            continue
        we.work_upsert(db, user_id, payload)
        synced += 1
    return synced


@router.get("/{r_id}/download")
def download_resume(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    user_id = current["user"].id
    resume = _owned_resume(db, user_id, r_id)
    path = _safe_artifact_path(resume.file_path, user_id)
    raw = path.read_bytes()
    if is_encrypted_resume(raw):
        try:
            plaintext = decrypt_resume_bytes(raw, user_id)
        except EncryptionError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored resume could not be decrypted",
            ) from None
    else:
        # Legacy plaintext file (before migration) — refuse if tampered/owned check passed;
        # serve and allow migration utility to upgrade it cleanly.
        plaintext = raw

    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", resume.title or "resume").strip("._") or "resume"
    safe_ext = resume.file_type if resume.file_type in _ALLOWED else "bin"
    return Response(
        content=plaintext,
        media_type=resume.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_stem}.{safe_ext}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{r_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resume(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    resume = _owned_resume(db, current["user"].id, r_id)
    root = settings.artifacts_path.resolve()
    user_root = (root / "resumes" / str(current["user"].id)).resolve()
    if resume.file_path:
        candidate = (root / resume.file_path).resolve()
        if user_root in candidate.parents and candidate.is_file():
            candidate.unlink(missing_ok=True)
    resume.soft_delete()
    db.commit()
    return None


@router.get("/{r_id}/versions", response_model=List[schemas.ResumeVersionRead])
def list_resume_versions(
    r_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    _owned_resume(db, current["user"].id, r_id)
    return (
        db.query(models.ResumeVersion)
        .filter(
            models.ResumeVersion.resume_id == r_id,
            models.ResumeVersion.is_deleted != True,  # noqa: E712
        )
        .order_by(models.ResumeVersion.created_at.desc(), models.ResumeVersion.id.desc())
        .all()
    )


@router.get("/{r_id}/versions/{v_id}/download")
def download_resume_version(
    r_id: int,
    v_id: int,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Download a tailored resume version as Markdown/plain text."""
    resume = _owned_resume(db, current["user"].id, r_id)
    version = (
        db.query(models.ResumeVersion)
        .filter(
            models.ResumeVersion.id == v_id,
            models.ResumeVersion.resume_id == r_id,
            models.ResumeVersion.is_deleted != True,  # noqa: E712
        )
        .first()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Resume version not found")

    lines = [f"# {resume.title} ({version.version_name})", ""]
    if version.content:
        lines.extend(["## Revision Notes", version.content, ""])
    if version.content_json:
        try:
            sections = json.loads(version.content_json)
        except (TypeError, json.JSONDecodeError):
            sections = {"content": version.content_json}
        if isinstance(sections, dict):
            for key, val in sections.items():
                lines.append(f"## {str(key).replace('_', ' ').title()}")
                if isinstance(val, list):
                    lines.extend(f"- {item}" for item in val)
                else:
                    lines.append(str(val))
                lines.append("")
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{resume.title}-{version.version_name}").strip("._") or "tailored-resume"
    return Response(
        content="\n".join(lines).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_stem}.md"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{r_id}/optimize", response_model=schemas.ResumeOptimizeOut)
async def optimize_for_job(
    r_id: int,
    payload: schemas.ResumeOptimizeIn,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    """Generate an ATS-tailored resume version with the configured AI model."""
    from ..services import ai_config, ai_providers

    resume = _owned_resume(db, current["user"].id, r_id)
    master_sections = payload.master_sections or {}
    if not master_sections:
        sections = (
            db.query(models.ResumeSection)
            .filter(models.ResumeSection.resume_id == resume.id)
            .order_by(models.ResumeSection.order_index)
            .all()
        )
        master_sections = {}
        for section in sections:
            try:
                master_sections[section.section_type] = json.loads(section.content)
            except (TypeError, json.JSONDecodeError):
                master_sections[section.section_type] = section.content
        if not master_sections:
            raise HTTPException(
                status_code=409,
                detail="Resume has no parsed sections; upload or edit the resume first",
            )

    if payload.job_id is not None and services.job.get_by_id(db, payload.job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")

    ai_config.activate_target(current["user"].id, "resume_tailoring", db=db)
    try:
        # The consent gate must judge the routed provider, not the env provider.
        ai_providers.enforce_hosted_consent(payload.hosted_consent)
        try:
            result = await services.ai.optimize_resume(
                master_sections=master_sections,
                job_title=payload.job_title,
                job_description=payload.job_description,
                company_summary=payload.company_summary,
                profile=payload.profile or {},
                user_id=current["user"].id,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("AI resume optimisation failed (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=502, detail="AI optimisation failed (downstream service error)"
            ) from None
    finally:
        ai_config.reset_target()

    services.resume_generate_version(
        db,
        resume_id=r_id,
        version_name="ai-optimized",
        content=result.revision_notes,
        content_json=json.dumps(result.optimized_sections),
        generated_from_job_id=payload.job_id,
        keyword_coverage=None,
    )
    db.commit()
    return result


@router.post("/{r_id}/generate-version", response_model=schemas.ResumeVersionRead)
def generate_version(
    r_id: int,
    payload: schemas.ResumeVersionCreate,
    current: dict = Depends(dependency.get_current_user),
    db: Session = Depends(get_db),
):
    _owned_resume(db, current["user"].id, r_id)
    if payload.generated_from_job_id is not None and services.job.get_by_id(db, payload.generated_from_job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    version = services.resume_generate_version(
        db, resume_id=r_id, **payload.model_dump()
    )
    db.commit()
    db.refresh(version)
    return version
