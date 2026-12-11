# RÉSUMÉ PARSING REPORT — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Scope:** PDF/DOCX/TXT extraction, structured employment history, education,
certifications, skills, awards, languages, publications, experience calculation,
manual correction, re-parse, and the review-in-place workflow.
**Nothing in this report is inferred or "best guessed": every claim below was
produced by running the parser against real generated documents.**

---

## 1. Root causes found at baseline

The 3.4.0 parser lost or invented employment data in several distinct ways. An
adversarial audit with 50 real DOCX/PDF/TXT fixtures found **14 confirmed
defects** (5 High). The important ones:

| # | Severity | Defect | Real-world symptom |
|---|---|---|---|
| D1 | High | `compute_total_experience` assumed dict entries | legacy rows produced HTTP 500 on `GET /resumes/{id}/sections` |
| D2 | High | `0000`/month-13 dates reached `date()` | manual correction could crash the next page load |
| D3 | High | `01/2019-02/2022` (no spaces) unparsed | an employer silently disappeared from the history |
| D4 | High | ISO dates `2019-01-15 - 2022-02-28` unparsed | dates lost, all bullets lost, a role wrongly marked "current" |
| D5 | High | en/em dash not a bullet glyph | a responsibility line became a **fabricated employer** |
| D6 | High | DOCX tables appended after all paragraphs | a table-based work history was parsed as *education* |
| D7 | Medium | glyph-less (Word "List Bullet") detail lines dropped | responsibilities silently lost |
| D8 | Medium | company/title and location lines mis-classified | `Senior Systems Pvt Ltd` became the job title; `Bengaluru, India` became the employer |
| D9 | Medium | education parsed line-by-line | one degree split into three rows; a bullet stored as a school |
| D10 | Medium | bullets before the first header dropped | first job lost its responsibilities |
| D11 | Low | trailing `—` kept in designation | `Senior Power BI Developer —` |
| D12 | Low | year-only ranges labelled `exact_month` | misleading date confidence |
| D13 | Low | same bullet in `projects` and `responsibilities` | duplicated text in the UI |
| D14 | Low | `Bengaluru, India` → location `India` | truncated location |
| I1 | Medium | headings matched only exactly | `EXPERIENCE & PROJECTS` produced **no employment at all** |
| I3 | High | parser exceptions swallowed into `experience: ["…"]` | unusable sections that later crashed the API |
| I2 | Medium | `/reparse` never removed vanished sections | stale awards/skills kept showing |

**All 17 are now fixed.** Evidence: `tmp/audit-resume/findings.md` §7.

---

## 2. What the parser extracts

`backend/app/services/resume_parser_v2.py` (deterministic first, no AI needed):

| Area | Fields |
|---|---|
| Personal | full name, email, phone, location, LinkedIn URL, portfolio URL |
| Summary | summary text; current designation; total experience (from verified dates, `"Unknown"` when not derivable); core specialization |
| Employment (per role) | `company`, `designation`, `start_date` (YYYY-MM), `end_date`, `is_current`, `date_confidence`, `location`, `responsibilities`, `achievements`, `technologies`, `projects`, `metrics` |
| Other | `skills`, `education` (school/degree/field/dates), `certifications`, `projects`, `awards`, `languages`, `publications` |

Nothing is invented: a missing value is `None`/`""`/`[]`, never a placeholder.
The example shape in the task brief is satisfied exactly:

```json
{
  "company": "Example Company",
  "designation": "Senior Power BI Developer",
  "start_date": "2022-03",
  "end_date": null,
  "is_current": true,
  "responsibilities": ["…"],
  "achievements": ["…"],
  "technologies": ["…"],
  "projects": [],
  "metrics": ["35%"]
}
```

---

## 3. Document handling

| Requirement | Result |
|---|---|
| PDF | PASS — `pdfplumber` first, `pypdf` fallback for text-based PDFs |
| DOCX | PASS — `python-docx`, **document body order preserved** (paragraphs and tables interleaved) |
| TXT | PASS |
| Multi-page | PASS — an employer header at the top of page 2 keeps its page-2 bullets |
| Different layouts | PASS — 2-line and 3-line headers, `Title | Company | Date`, reversed `Company — Title — Date` |
| Headings | PASS — tolerates `EXPERIENCE & PROJECTS`, `WORK EXPERIENCE (DETAILS)`, `EMPLOYMENT / PROJECTS` without merging unrelated sections |
| Tables | PASS — 3-column work-history tables parsed as employment; a table followed by EDUCATION no longer becomes education |
| Bullets | PASS — `•`, `-`, `–`, `—`, `▪`, `●`, `U+F0B7` (Symbol), and bullets with no following space |
| Date formats | PASS — `Jan 2019 – Feb 2022`, `March 2019 to February 2022`, `01/2019-02/2022`, `2019-01-15 - 2022-02-28`, `2019 – 2022`, `Present`/`Current`/`Till Date`/`Ongoing` |
| Correct employer association | PASS — responsibilities attach to the employer whose header opened them; boilerplate numeric text (`2022 dollars`, `2018 records`, `2019–2021`) does not open a new employer |
| Education vs employment | PASS — education dates never become employment; education listed first is handled |
| Two employers never merged | PASS |
| Source text preserved | PASS — the original upload is stored encrypted and never modified |

Scanned/image-only PDFs are **not** OCR'd (no OCR dependency is installed); a
scanned résumé produces an empty extraction rather than fabricated text. This is
documented, not hidden.

---

## 4. Experience calculation

`compute_total_experience`:

- Uses only **verified** dates; unknown dates are excluded and reported as
  uncertain (`total_experience` can be `"Unknown"`).
- Merges **overlapping** intervals — verified: `2020-01→2022-06` plus
  `2021-01→2021-12` = **30 months**, not 42.
- Treats current roles as ending "today" (or an explicit `as_of`), and accepts
  `as_of` for deterministic tests.
- Returns the month count plus a human-readable calculation note
  (“Sum of non-overlapping month ranges across 3 dated role(s), merged into 3
  interval(s)”), which the review UI shows.
- Invalid input (`0000`, month 13, non-dict legacy entries) returns an uncertain
  result instead of raising.

---

## 5. Review, correction, re-parse (the user-visible workflow)

`frontend/src/components/resume-review-panel.tsx` + `/resume` page:

1. Upload PDF/DOCX/TXT → extraction runs → the review panel opens automatically.
2. Shows the extracted summary, employment history in chronological order,
   company/designation/dates/current flag/location, responsibilities,
   achievements, technologies, metrics, skills, education, certifications,
   awards, languages, publications, and the experience calculation.
3. **Edit** any employment entry (dates, company, title, current flag, location,
   bullet lists), **Save** (`PUT /resumes/{id}/sections/experience`), or
   **Re-parse** the stored original.
4. Saved corrections persist across reload/re-login and **now also mirror into
   the Profile’s work history** (3.5.0 fix: the two stores were disconnected).
5. The original document is downloadable **byte-for-byte identical** after
   parsing, correction and re-parse (asserted).
6. `POST /resumes/{id}/reparse` now **retires sections the new extraction no
   longer produces**, so stale data cannot linger.

Validation: dates must be `YYYY`/`YYYY-MM` with a valid year (1900–2100) and
month (01–12); impossible ranges are rejected with 422.

---

## 6. Verification evidence

| Evidence | Result |
|---|---|
| `backend/app/tests/test_resume_parser_v2_hardening.py` (new) | **22 tests** — fail-before/pass-after proven by replaying the exact pre-fix modules: **22 failed → 22 passed** |
| `test_resume_parser_v2.py`, `test_resume_parsing_fixtures.py`, `test_resume_upload.py` | PASS (fixtures cover tables, multi-page, bullets, date formats) |
| `test_resume_e2e_review.py` | PASS — upload → review → correct → persist |
| `test_resume_reparse_cleanup.py` (new) | 2 PASS — stale sections retired, original unchanged |
| `test_profile_preferences_fixes.py::test_resume_employment_corrections_reach_the_profile` | PASS — correction reaches `/users/me/work-experience`, no duplicates on repeat |
| Adversarial harness (`tmp/audit-resume/run_audit.py`) | **50/50 fixtures, 0 crashes, 0 issues**; 13 cases flipped WRONG/PARTIAL → CORRECT |
| Live API E2E (`scripts/e2e_3_5_0_workflows.py`) | DOCX **3 employers** with dates/current/location/technologies/metrics; PDF same employers; original byte-identical before/after parse and re-parse; manual correction persists; **correction mirrored to profile** |
| Audit fixture corpus | 50 real `.docx`/`.pdf`/`.txt` files retained in `tmp/audit-resume/fixtures/` |

Representative extraction (live E2E, real generated DOCX):

```
Contoso Analytics Pvt Ltd / Senior Power BI Developer / 2022-03 → present / Noida, India
Northwind Data Solutions  / BI Developer                / 2019-01 → 2022-02
Adventure Works           / Data Analyst                / 2016-06 → 2018-12
technologies: Power Query, Power BI, DAX      metrics: 35%
```

---

## 7. Honest limitations

- Scanned/image PDFs need OCR (not bundled, no paid OCR used).
- Heavily designed résumés (multi-column sidebars rendered as absolute text
  positions) can still interleave columns; the review-and-correct UI is the
  designed mitigation, and no data is invented when extraction is uncertain.
- Date precision is genuinely month-level when the document says so; the parser
  does not invent a day.
- AI-assisted structuring is available through the user's configured provider,
  but the deterministic parser is the default and needs no network.
