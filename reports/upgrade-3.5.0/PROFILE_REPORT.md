# PROFILE REPORT — JobPilot Pro 3.5.0

**Date:** 2026-12-11
**Scope:** the missing Profile tab (root cause, restoration), the 15 required
profile capabilities, edit/save/cancel, validation, persistence, navigation.

---

## 1. Root cause of the "missing Profile tab" (baseline)

Not a permissions bug and not an API bug. The profile API (`/api/v1/users/me/*`)
was complete and healthy; the frontend simply had **no `/profile` route and no
navigation entry**. `frontend/src/app/profile/` did not exist, so there was
nothing for the sidebar to link to.

Two additional issues made the tab fragile once created:

1. A brand-new account registered **without a display name** had no
   `user_profiles` row, so `GET /users/me/profile` returned 404 and the new page
   showed a red "Profile not found" error.
2. `GET /users/me/preferences` lazily inserted **fabricated defaults** ("Delhi,
   Gurugram, Noida, Delhi NCR, Remote", an invented Power-BI skill list), which
   the brand-new Profile tab then displayed as if the candidate had entered them.

All three are fixed.

---

## 2. The 15 required capabilities

| # | Capability | Control | API | Status |
|---|---|---|---|---|
| 1 | Personal information | `full_name` | `GET/PUT /users/me/profile` | **PASS** |
| 2 | Contact information | email, phone | same | **PASS** (email validated; separate from the login email by design, with a note) |
| 3 | Professional headline | `headline` | same | **PASS** |
| 4 | Professional summary | `bio_summary` | same | **PASS** |
| 5 | Total experience | `total_experience_years` | same | **PASS** (validated 0–60) |
| 6 | Employment history | add / edit-in-form / delete, plus automatic mirror of résumé-review corrections | `GET/POST/DELETE /users/me/work-experience` | **PASS** (edit is delete+re-add at the API level — see §6) |
| 7 | Skills | add/delete | `/users/me/skills` | **PASS** |
| 8 | Education | add/delete incl. start date and end date | `/users/me/education` | **PASS** |
| 9 | Certifications | add/delete incl. issue date | `/users/me/certifications` | **PASS** |
| 10 | Preferred job titles | `target_designations` | `/users/me/preferences` | **PASS** |
| 11 | Preferred locations | `preferred_locations` | same | **PASS** (empty until the user types) |
| 12 | Salary expectations | min/max, labelled **INR / year** | same | **PASS** |
| 13 | Work preferences | employment types, seniority, max job age, remote | same | **PASS** |
| 14 | Résumé documents | list + link to Résumé Studio | `GET /resumes?is_master=true` | **PASS** |
| 15 | Profile completion indicator | 16 items incl. salary + work preferences, `role="progressbar"` | computed | **PASS** |

---

## 3. Edit / Save / Cancel / validation / feedback

| Requirement | Result | Evidence (real Chrome) |
|---|---|---|
| Edit profile | **PASS** | every field editable; sub-records add/delete |
| Save changes | **PASS** | “Profile saved.” + value persists |
| Cancel changes | **PASS** | restores the last saved snapshot (`Saved Headline` regained after typing an unsaved value) |
| Validation | **PASS** | email format (client + server 422), salary ≥ 0 and min ≤ max, experience 0–60, URL scheme, `end_date >= start_date`, current role cannot have an end date |
| Success feedback | **PASS** | sticky status banner, scrolled into view and focused (`tabindex=-1`) |
| Error feedback | **PASS** | same banner for errors; `aria-invalid` + `aria-describedby` on the offending field; first invalid field focused |
| No unsaved-edit loss | **PASS** | adding/removing a sub-record refreshes **only that collection**; dirty form fields survive |
| Persistence after refresh | **PASS** | headline/location survive a reload |
| Persistence after logout/login | **PASS** | values survive a fresh login (browser + API) |

API-level persistence was additionally verified across a **fresh login** for
profile, preferences, work history, skills, education and certifications.

---

## 4. Navigation (the actual "missing tab" fix)

- `/profile` exists (`frontend/src/app/profile/page.tsx`) and is reachable from
  **My Profile** in the “Profile & documents” sidebar group.
- Desktop sidebar is now **viewport-pinned** (`sticky`, `h-screen`, internally
  scrolling nav, Sign out pinned) — it no longer scrolls away on a long page.
- All twelve required destinations exist and render; the 17 destinations are
  reachable on desktop and — new in 3.5.0 — on tablet/phone via a sixth **More**
  bottom-bar item that opens an accessible sheet (aria-modal, labelled, Tab trap,
  Esc closes and returns focus, no 390 px overflow).
- Active state is unique per page (longest-prefix match), including
  `/settings/preferences`.
- No internal link points at a non-existent route; anonymous/expired access
  redirects to `/login?next=…`.

---

## 5. Defects found by the adversarial UX audit and fixed

| # | Defect | Status |
|---|---|---|
| D1 | Fabricated preference defaults shown as user data | **FIXED** (backend empty defaults + data-clean migration) |
| D2 | Résumé-review employment never reached the profile | **FIXED** (corrections mirror into `work_experience`, deduplicated) |
| D3 | No date-order validation | **FIXED** (422 + inline guard) |
| D4 | Saved LinkedIn/portfolio URL could not be cleared | **FIXED** (explicit clear semantics) |
| D5 | Unsaved edits wiped by a sub-record refresh | **FIXED** |
| D6 | New account saw a red “Profile not found” | **FIXED** (empty profile provisioned; friendly first-run panel) |
| D7 | Feedback banner off-screen for lower forms | **FIXED** (sticky + scroll/focus) |
| D8 | Desktop sidebar not viewport-pinned | **FIXED** |
| D9 | 12 of 17 destinations unreachable < 1024 px | **FIXED** (“More” sheet) |
| D10 | AI output dumped as raw JSON | **FIXED** (typed rendering; raw payload in a collapsed `<details>`) |
| D11 | Preferences page allowed Save over a failed load | **FIXED** (read-only error state + Retry, no Save) |
| D12 | Nonsense profile data accepted by the API | **FIXED** (email regex, experience range) |
| D13 | “Not set” account name | Documented; the account has no display-name column — the profile name is the source of truth |
| D14 | Missing education start / certification issue dates | **FIXED** |
| D15 | Sub-records cannot be edited in place | **PARTIAL** — backend exposes only POST/DELETE for these collections; the UI offers delete + re-add. No fake update path was added. |
| D16 | Completion indicator incomplete/inflated | **FIXED** (16 items; 0 years and empty locations count as missing) |
| D17 | Fabricated preference fallbacks on AI Settings | **FIXED** (explicit unavailable state) |
| D18 | Stale “Orion” branding, invented mock-interview role, no salary units, duplicate settings | **FIXED** (renamed, empty placeholder, INR/year, cross-links) |
| D19 | Accessibility gaps | **FIXED** (labels, aria-invalid/describedby, focus management, ≥24 px hit areas) |

Responsive: no horizontal overflow at 1440×900, 1280×800 or 390×844.

---

## 6. Honest limitations

- **D15** — work experience / education / certifications can be added and
  deleted, not edited in place, because the API has no update endpoint. Fixing
  it properly needs PUT/PATCH routes plus audit-history considerations; it is
  listed as a residual gap rather than silently faked.
- Profile “email” is a contact field on the profile, **not** the login identity;
  changing it does not change the account login email.
- Salary is stored as an integer amount per year in INR (no multi-currency
  conversion); the label is explicit.
- The completion indicator is guidance, not a gate: nothing is blocked.

---

## 7. Evidence

| Evidence | Result |
|---|---|
| `scripts/browser_e2e_3_5_0.mjs` (real Chrome, production build) | **22/22 PASS** — profile nav visible, all required sections present, save + refresh + logout/login persistence, no console errors |
| `backend/app/tests/test_profile_persistence.py` | PASS |
| `backend/app/tests/test_profile_preferences_fixes.py` (new) | 9 PASS — empty defaults, provisioning, URL clearing, validation, résumé→profile sync |
| `backend/app/tests/test_users.py`, `test_master_hardening.py` | PASS (preferences now assert honest empty defaults + round-trip) |
| `tmp/audit-ux/findings.md` | 19 defects with browser-measured evidence + fix log |
| `tmp/e2e-3.5.0-browser/results.json` | machine-readable browser results |
