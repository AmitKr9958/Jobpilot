# ATS Field-Classification Accuracy

**Measured:** 2026-12-18 · **Harness:** `node scripts/ats_accuracy.mjs` · **Raw output:** `tmp/ats-accuracy/results.json`
**Method:** independent DOM ground truth vs the product's detector (`POST /sessions` on the local browser service), matched one-to-one by `name`, else by normalised `label` + control type.

---

## 1. Results

| Platform | Page | Ground-truth controls | Detected | Matched | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| Ashby | TechTorch application | 10 | 10 | 8 | 0.80 | 0.80 | **0.80** |
| Greenhouse | GitLab live posting | 27 | 20 | 15 | 0.75 | 0.556 | **0.638** |
| Lever | Lever demo `/apply` | 52 | 51 | 51 | 1.00 | 0.981 | **0.99** |
| **Overall (macro)** | — | 89 | 81 | 74 | **0.85** | **0.779** | **0.809** |

Workday was **not scored**: the public tenant returned an empty JS shell (no hydrated form) within
45 s. Reporting a number there would be invented.

## 2. What the numbers mean

- **Lever** is effectively complete: 51 of 52 visible controls detected and correctly typed.
- **Ashby** detects all 10 controls but only 8 match: the two misses are label/type disagreements on
  system fields (`_systemfield_*`), i.e. a *labelling* gap, not a detection gap.
- **Greenhouse** is the real gap: 7 of 27 visible controls are not reported (recall 0.556) and 5 of the
  20 reported do not match ground truth. Root cause is not yet isolated — candidates are the product's
  visibility heuristic and its label extraction on the GitLab form. This is now a measurable target
  with a reproducible failing case.

## 3. Methodology and honesty boundary

- Ground truth is extracted from the **same public page**, in a separate browser context, by code that
  does not share the product's label/visibility helpers. It is *independent in implementation*, not in
  data source; A/B rendering between two loads can still differ.
- Matching is greedy and requires an exact `name`, or an exact normalised label plus identical control
  type. Renamed/labelled variants therefore count as misses, which is conservative.
- No login, CAPTCHA bypass, filling or submission occurs. Pages with a wall would be flagged and
  excluded from scoring.
- Pages whose ground truth is empty are **not scored** (they are board/index pages, not forms).

## 4. Reproduce

```powershell
cd C:\Users\amitk\jobpilot-pro
node scripts/ats_accuracy.mjs
```

The harness starts a headless browser service on port 8795, resolves a current Greenhouse posting and
a Lever apply URL through their public APIs, and writes `tmp/ats-accuracy/results.json`.

## 5. Known limitations

- One posting per platform; not a population sample.
- Multi-step forms are measured on their first step only.
- Workday unverified; SmartRecruiters/iCIMS/Taleo remain fixture-only.
- Classification *meaning* (does "Expected CTC" map to salary?) is not measured here — this report
  covers control detection and typing.
