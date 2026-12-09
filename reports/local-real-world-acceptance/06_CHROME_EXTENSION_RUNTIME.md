# 06 — CHROME EXTENSION INSTALLATION AND RUNTIME

| Check | Result |
|---|---|
| Extension build | MV3 3.4.0, 15 entries |
| Installed in Google Chrome | YES — dedicated Chrome profile via CDP `Extensions.loadUnpacked` (Chrome blocks automated install into the default profile) |
| Extension ID | `feglofhbklohjbijgknnjplmefndeapk` |
| Service worker | alive |
| Popup | opens; renders "JobPilot Pro v3.4.0", side panel and settings links |
| Backend connectivity from extension | `GET /api/v1/health` 200 |
| Full extension E2E | **23/23 twice** (detection, sync, match, autofill, no-submit, restart) |
| Console/service-worker errors | none observed in E2E |
| Autofill submission | never submits (submit count 0) |

## Normal-profile installation

Manual step required for the user's existing Chrome profile (security restriction): `chrome://extensions` -> Developer mode -> **Load unpacked** -> `C:\Users\amitk\jobpilot-pro\apps\extension\dist`. Unrelated extensions/data were not touched.

Evidence: `tmp/chrome-install/evidence.json`, `tmp/chrome-install/app-login.png`.
