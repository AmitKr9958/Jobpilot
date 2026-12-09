# 06 — RÉSUMÉ SIDE-BY-SIDE COMPARISON (P1)

## Implemented (backend)

`backend/app/services/resume_compare.py` + `GET /api/v1/resumes/{id}/compare/{other_id}`:

- Loads the extracted `ResumeSection` rows of both résumés (ownership enforced for both).
- Produces section-level **added**, **removed** and **modified** lines using `difflib.SequenceMatcher` opcodes.
- Handles JSON-parsed sections and plain text; flattens nested structures deterministically.
- Never modifies either résumé and never auto-accepts a generated change.
- Response includes `sections[]`, `summary{added,removed,modified,sections_changed}` and a note that this is section-level text comparison, not pixel-accurate visual diff.

## Tests (2 passed)

- Detects an added experience line ("Fabricated Industries") and added skill ("Microsoft Fabric").
- Original résumé rows unchanged after comparison.
- Cross-user access returns 404; unauthenticated returns 401.

## Not implemented

- Frontend comparison UI (accept/reject/edit/restore/save/download controls).
- PDF/DOCX visual formatting comparison (explicitly out of scope for this implementation; text comparison only).
- Export of a merged, approved version.

## Classification

**Implemented:** comparison engine + API. **Tested/Passed:** 2 tests. **Not executed:** UI, export, large-file/PDF/DOCX comparisons. **Future:** comparison workspace wired to the existing résumé studio.
