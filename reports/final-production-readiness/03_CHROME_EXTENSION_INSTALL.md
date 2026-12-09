# 03 — CHROME EXTENSION INSTALLATION AND RUNTIME

## Installed and verified in Google Chrome 158.0.8127.108 (not Edge)

Evidence: `tmp/chrome-install/evidence.json`, `tmp/chrome-install/app-login.png`.

| Check | Result |
|---|---|
| Built MV3 dist | 15 entries, manifest **3.4.0** |
| Loaded via CDP `Extensions.loadUnpacked` | extension id `feglofhbklohjbijgknnjplmefndeapk` |
| Service worker present | **yes** |
| Popup opens and renders | **yes**: "JP JobPilot Pro v3.4.0 … Open Command Center" |
| Backend connectivity from extension page | `GET /api/v1/health` **200**, version 3.4.0, schema ok |
| Application loads in Chrome | `http://127.0.0.1:3000/login` **200**, title "JobPilot Pro" |
| Autofill never submits | verified by extension E2E (submit count 0) |
| Background/service-worker errors | none observed in E2E |

## Profile choice (important)

Chrome stable blocks remote-debugging installation into the user's **existing default profile**. To avoid touching or risking the user's data/unrelated extensions, installation was verified in a **dedicated Chrome profile** (`tmp/chrome-install-profile`). The user's normal Chrome was opened to the application separately.

## Manual install for the user's normal profile

1. Open `chrome://extensions` in Google Chrome.
2. Enable **Developer mode** (top-right).
3. Click **Load unpacked** and select `C:\Users\amitk\jobpilot-pro\apps\extension\dist`.
4. Pin "JobPilot Pro"; open **AI & Privacy Settings**, paste a backend session token from the app, then sync.
