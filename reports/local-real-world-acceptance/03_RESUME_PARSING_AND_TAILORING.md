# 03 — RÉSUMÉ PARSING AND AI TAILORING ACCURACY

Synthetic master résumé facts: Senior Power BI Developer at Contoso Analytics Pvt Ltd (2017–2024), B.Tech Computer Science (DTU), Microsoft Certified: Power BI Data Analyst Associate, Power BI/DAX/Power Query/SQL/Fabric, 35% load-time reduction.

| Check | Result |
|---|---|
| Upload/parse (TXT) | **PASS** — sections: summary, skills, experience, education, certifications |
| AI tailoring call | **PASS** — Ollama `qwen2.5:3b`, 84 s (second run), 175–234 s (first runs) |
| Master résumé overwritten | **NO** — sections byte-identical before/after |
| Fabricated metrics | **NONE** — allowed % set from master = {"35%"}; optimized output added none |
| Fabricated employers | **NONE** — "Contoso Analytics Pvt Ltd" is the verified employer; earlier flag was a harness artifact (empty master map) |
| Education/certification preserved | PASS — facts remain in master; optimize output constrained to provided facts |
| Download/readable output | Download endpoint unchanged and previously verified; optimized sections returned as structured JSON via API/UI |

## Defects found and fixed

- **Critical:** cover-letter generation adopted "recent graduate/entry-level" framing for a senior candidate. Fixed by (a) passing work experience/education/certifications into the prompt, (b) explicit anti-fabrication seniority rules, (c) a runtime factual guard with one strict retry then a factual template fallback, (d) 4 regression tests.
- Harness section-shape bug (see `02`), fixed.

Evidence: `tmp/acceptance-3.4.0/tailoring-evidence.json`, `ai-accuracy-evidence.json`.
