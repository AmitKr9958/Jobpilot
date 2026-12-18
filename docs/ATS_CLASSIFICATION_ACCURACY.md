# ATS Field-Classification Accuracy

**Measured:** 2026-12-18 · **Harness:** `node scripts/ats_accuracy.mjs` · **Raw output:** `tmp/ats-accuracy/results.json`
**Method:** independent DOM ground truth vs the product's detector (`POST /sessions` on the local browser service), matched one-to-one by `name`, else by normalised `label` + control type.

---

## 1. Results

| Platform | Page | Ground-truth controls | Detected | Matched | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| Ashby | TechTorch application | 10 | 10 | 9 | 0.90 | 0.90 | **0.90** |
| Greenhouse | GitLab live posting | 20 | 20 | 18 | 0.90 | 0.90 | **0.90** |
| Lever | Lever demo `/apply` | 51 | 51 | 51 | 1.00 | 1.00 | **1.00** |
| **Overall (macro)** | — | 81 | 81 | 78 | **0.933** | **0.933** | **0.933** |

Workday was **not scored**: the public tenant returned an empty JS shell (no hydrated form) within
45 s. Reporting a number there would be invented.

## 2. What the numbers mean

- **Lever** is complete: 51 of 51 usable controls detected and correctly typed.
- **Greenhouse** reaches 0.90 after fixing the product's label extraction (below). The remaining
  mismatch is a single pair of labels whose text differs by more than punctuation.
- **Ashby** reaches 0.90. The residual miss is a visually-hidden file input: ground truth cannot read
  a label for it, while the product reports the nearby text "Autofill from resume".

### Corrections made during measurement (why the first numbers were lower)

1. **Ground truth bug, not a product bug.** The first run counted seven `opacity: 0` Greenhouse
   inputs — layout placeholders that are invisible and unusable. The product correctly excluded them;
   the harness now applies the same visibility rule. Greenhouse truth fell 27 → 20.
2. **Real product defect fixed.** The product concatenated a field's explicit label with its wrapping
   `<label>` text, producing `"First Name* First Name"`. `labelOf` in `agent/browser-service.mjs` now
   keeps the shortest confident label, which took Greenhouse 0.75 → 0.90 and the overall macro
   F1 from 0.85 → 0.933. Browser-service suite still 42/42.
3. **Ground-truth typing corrected.** A typeless `<input>` was classified as `"input"`; the product
   (correctly) says `"text"`. That mismatch cost a genuine Ashby match.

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
