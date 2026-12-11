# JobPilot Pro 3.5.0 — Release Notes

**Release date:** 2026-12-11
**Type:** local, zero-cost release candidate
**Baseline:** 3.4.0 (`d182477`, branch `final/production-readiness`)

---

## Highlights

1. **Bring your own AI.** Any number of independent providers (Ollama, OpenAI,
   DeepSeek, OpenRouter, Gemini, Anthropic, Groq, any OpenAI-compatible
   endpoint), each with its own key, base URL and model; per-task routing with an
   optional explicit fallback; live Test Connection and model discovery;
   per-request usage attribution.
2. **Résumé parsing that actually extracts employment history.** 14 confirmed
   defects fixed (5 High), covering no-space/ISO dates, DOCX tables in document
   order, dash bullets, Word list bullets, education fragmentation, heading
   variants, and two crash paths. Correction is editable and mirrored into the
   Profile.
3. **The Profile tab exists — and is honest.** It always existed in the API; now
   it is in the navigation, resilient for new accounts, validated, accessible,
   responsive, and it never invents personal data.
4. **Jobright-competitive core flows** — discovery with filters and duplicate
   detection, explainable matching, master vs tailored résumé comparison,
   fact-checked cover letters, applications/analytics/alerts — with the
   external integrations we cannot provide clearly marked.
5. **Security hardening** — DNS-aware SSRF protection, consent judged against the
   real endpoint, no secret suffix in masks, provider-id uniqueness at the
   database layer, AI failure metering, and 409s instead of opaque 500s.

---

## Breaking changes

None for existing local users. Existing env-configured AI continues to work.
New accounts no longer receive fabricated preference defaults (“Delhi, Gurugram,
Noida, Delhi NCR, Remote”, invented Power-BI skills); a migration clears those
placeholders from untouched rows only (rows where the user changed any field are
left alone).

---

## Database

Two additive migrations plus one constraint migration (single head):

| Revision | Purpose |
|---|---|
| `a6d3f8c04e21` | per-user AI provider config + routing rules |
| `c4a7e91b2d63` | `ai_usage_logs.status` / `.error` |
| `d9f1c2a75e10` | clear fabricated preference defaults (conservative, no-op downgrade) |
| `e1a2b3c4d5e6` | partial unique index on live AI provider ids per user; de-duplicates older rows by soft-deleting |

Run `alembic upgrade head` on a **copy** of your database first; verified on a
disposable PostgreSQL database (41 tables, single head).

---

## What was verified (this release candidate)

| Check | Result |
|---|---|
| Backend suite, twice | **320 passed, 6 skipped** (both runs) |
| Live API user workflows A–H | **100/100 checks** |
| Real Chrome UI | **22/22** |
| Real Chrome résumé review | **11/11** |
| Chrome MV3 extension (synthetic fixtures) | **19 pass / 1 blocked / 20** |
| TypeScript / ESLint / production build | exit 0 / exit 0 / exit 0 |
| Alembic on disposable PostgreSQL | single head, 41 tables |

---

## Known limitations (see `KNOWN_LIMITATIONS.md`)

- No live job-board aggregation, recruiter database, cloud sync or real-ATS
  verification — those need paid or authorized external services and are marked
  **not available**.
- Real paid AI providers were not contacted (zero-cost constraint); their adapters
  are implemented and unit-tested. Configure your own key to use them.
- Scanned PDFs are not OCR'd; profile sub-records are add/delete, not in-place
  edit; `mock_interview` routing is not AI-backed yet; DNS rebinding is reduced
  but not fully eliminated.
- **No application is ever submitted automatically**, and no CAPTCHA or anti-bot
  control is bypassed.

---

## Artifacts

- `releases/jobpilot-pro-3.5.0-source.zip`
- `releases/jobpilot-pro-3.5.0-chrome-extension.zip`
- `releases/jobpilot-pro-3.5.0-SHA256SUMS.txt` and per-file `.sha256`
- `releases/jobpilot-pro-3.5.0-release-manifest.json`
- Reports: `reports/upgrade-3.5.0/` (baseline, AI, résumé, profile, gap analysis,
  E2E, security, user guide)
- The previous 3.5.0 build is preserved in `releases/archive-2026-12-10/`.
