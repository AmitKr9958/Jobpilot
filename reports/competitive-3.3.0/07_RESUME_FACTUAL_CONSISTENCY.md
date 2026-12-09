# 07 — RÉSUMÉ FACTUAL CONSISTENCY

## Implemented

Part of `resume_compare.py`:

- Extracts facts from experience, education, certifications and skills sections of both versions.
- Emits **high-severity** warnings for new employers/titles/degrees/certifications/skills that exist only in the modified résumé.
- Emits **high-severity** warnings for numeric claims that appear only in the modified version.
- Emits **medium-severity** warnings for new years/dates.
- Warnings are advisory only; the original document is preserved and nothing is auto-accepted.

## Tests

| Scenario | Result |
|---|---|
| New employer added | detected (`added_employer/title` warning) |
| New skill/technology added | detected |
| Original preserved | verified (rows unchanged) |
| Ownership enforcement | verified (404/401) |

## Limitations

- Fact extraction is line/token-based, not a resume ontology; unusual formatting may need manual review.
- No automated accept/reject workflow yet.
- Numbers are flagged, not verified against evidence (by design: the tool must not invent verification).

## Classification

**Implemented:** warning engine. **Tested/Passed:** included in the 2 comparison tests. **Not executed:** UI review workflow. **Future:** LLM-assisted consistency review with explicit human approval.
