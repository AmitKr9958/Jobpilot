# 05 — FUZZY JOB DEDUPLICATION (P1)

## Implemented

`backend/app/services/job_dedupe.py`:

- Normalization: Unicode NFKC, punctuation/whitespace, company suffixes (Inc/LLC/Pvt/Ltd…), title abbreviations (Sr→Senior, Dev→Developer, BI→Business Intelligence), tracking-parameter stripping and URL canonicalization, location noise (country/remote words).
- Levels: **exact** (canonical URL or same source+extern_id), **high** (same company + normalized title + compatible location + description similarity ≥ 0.6), **review** (weighted fuzzy), **separate**.
- False-positive protection: different cities never auto-merge; conflicting seniority is flagged; title alone never auto-merges.
- Endpoint: `GET /api/v1/jobs/{id}/duplicates` returns candidate jobs with `decision`, `score`, `evidence`; nothing is merged and no DB writes occur.

## Tests (8 passed)

- URL tracking parameters ignored; company/title normalization; location compatibility.
- Labelled dataset of 8 pairs (exact duplicates, URL variants, company spelling, seniority abbreviation, same title/different city, same company/different role, different company, same role/site).
- **Precision 1.0** (0 auto-merge false positives), **recall 1.0** on the 8-pair labelled set; small dataset, so thresholds remain conservative.
- Endpoint tests: evidence returned; different-city candidate is **not** high; 401 unauth; 404 unknown job.

## Limitations

- No automatic merging is performed (by design); no dedupe state persisted yet.
- Cross-provider duplicate UX (grouped canonical job with sources) is not built.
- Precision measured on a small labelled set, not production-scale data.

## Classification

**Implemented:** engine + endpoint. **Tested/Passed:** 8 tests. **Not executed:** large-scale precision/recall. **Future:** merge workflow with review queue and provenance grouping.
