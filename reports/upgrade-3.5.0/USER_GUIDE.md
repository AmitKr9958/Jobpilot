# USER GUIDE — JobPilot Pro 3.5.0

A local-first job-search and application assistant. It runs on your machine, uses
**your** AI provider (or none at all), and **never submits an application for
you** — you review and submit.

**Contents**
1. [Start the app](#1-start-the-app)
2. [Add an AI provider](#2-add-an-ai-provider)
3. [Configure multiple API keys](#3-configure-multiple-api-keys)
4. [Select a different model for each task](#4-select-a-different-model-for-each-task)
5. [Test an API connection](#5-test-an-api-connection)
6. [Upload and parse a résumé](#6-upload-and-parse-a-résumé)
7. [Correct employment history](#7-correct-employment-history)
8. [Edit your Profile](#8-edit-your-profile)
9. [Discover jobs](#9-discover-jobs)
10. [Tailor a résumé for a job](#10-tailor-a-résumé-for-a-job)
11. [Generate cover letters](#11-generate-cover-letters)
12. [Use Chrome autofill](#12-use-chrome-autofill)
13. [Track applications](#13-track-applications)
14. [Interview preparation and analytics](#14-interview-preparation-and-analytics)
15. [Privacy, safety and troubleshooting](#15-privacy-safety-and-troubleshooting)

---

## 1. Start the app

You need: Python 3.11+, Node 20+, and (optionally) Ollama for a fully local model.

```powershell
# Terminal 1 — backend
cd C:\Users\amitk\jobpilot-pro\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — frontend (development)
cd C:\Users\amitk\jobpilot-pro\frontend
npm run dev            # http://127.0.0.1:3000
```

Production build (what this release was verified against):

```powershell
cd frontend
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
$env:ALLOW_INSECURE_LOCAL_API="true"   # local HTTP only
npm run build
$env:PORT="3002"; node server.js       # http://127.0.0.1:3002
```

First visit: **Create an account** (email + password). Everything is stored in
your local database; there is no cloud account.

> **Optional local model.** Install Ollama, then `ollama pull qwen2.5:3b`.
> JobPilot provisions a local “Ollama (local)” provider for a new account, so it
> works with no key and no internet.

---

## 2. Add an AI provider

**Sidebar → AI Settings** (`/settings`).

1. In *Add a provider*, pick a **template** (Ollama, OpenAI, DeepSeek,
   OpenRouter, Gemini, Anthropic, Groq, or “Custom OpenAI-compatible”).
   The template only fills in sensible starting values — every field is editable.
2. **Provider ID** — a short unique handle (e.g. `deepseek-work`).
3. **Provider name** — anything you like (e.g. `DeepSeek (work key)`).
4. **Base URL** — e.g. `https://api.deepseek.com/v1`. For a self-hosted gateway,
   use its URL (HTTPS required unless it is on `127.0.0.1`).
5. **API key** — pasted into a password field. It is encrypted with AES-256-GCM
   before storage and is never sent back to the browser.
6. **Model** — type the model ID, or click **Discover models** after saving to
   list what the provider offers.
7. Click **Test connection** (optional but recommended), then **Save provider**.
8. Toggle **Set as default provider** if this one should handle tasks you have not
   routed explicitly.

You can add as many providers as you want. Use **Edit** to change one — leave the
API key field blank to keep the stored key, or type a new one to replace it.
**Delete** removes the provider (and its routes) but keeps an audit tombstone.

**Supported out of the box:** Ollama (local), OpenAI, DeepSeek, OpenRouter,
Google Gemini (OpenAI-compatible endpoint), Anthropic Claude, Groq, and any other
OpenAI-compatible endpoint (vLLM, LM Studio, LiteLLM, Together, Fireworks, …).

---

## 3. Configure multiple API keys

Each provider has **its own** key. JobPilot never assumes one key works for
another provider.

Example setup:

| Provider | Base URL | Key | Model |
|---|---|---|---|
| `deepseek-work` | `https://api.deepseek.com/v1` | key A | `deepseek-chat` |
| `openrouter-free` | `https://openrouter.ai/api/v1` | key B | `…:free` |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai` | key C | `gemini-flash-latest` |
| `local-ollama` | `http://127.0.0.1:11434/v1` | *(none)* | `qwen2.5:3b` |

Each row shows a fixed `••••••••` mask when a key is stored — never part of the
secret.

---

## 4. Select a different model for each task

**AI Settings → Per-task model routing.** For each task choose a provider, a
model, and (optionally) a fallback provider/model:

- Job description analysis
- Job matching
- Résumé tailoring
- Cover letters
- Interview preparation
- Mock interviews
- Career assistant
- Screening questions

Click **Save task routing**. Unassigned tasks use the default provider.

Rules that protect you:
- The model you pick is the model actually sent (verified by tests).
- A **fallback is used only if you configure one**; otherwise a failure is shown
  as a clear message (or a draft labelled `template`), never as a silent switch
  to another vendor.
- If you disable/delete the provider a task points at, that task fails with an
  actionable 409 message instead of quietly using something else.
- **Usage & request history** shows the provider, model, status
  (`ok` / `fallback` / `template` / `error`), latency and tokens for each call.

---

## 5. Test an API connection

Two ways:

1. **Before saving** — fill in Base URL, API key and model, click
   **Test connection**. The result includes latency and the model's real reply
   (or a precise error: rejected key, wrong URL/path, redirect, rate limit,
   unreachable).
2. **After saving** — per-provider **Test connection**, and **Discover models**.

Connection tests are rate-limited (20/minute) so they cannot be used to probe
your network.

---

## 6. Upload and parse a résumé

**Sidebar → My Résumés** (`/resume`).

1. Choose a **PDF**, **DOCX** or **TXT** file (max 10 MB) and click **Upload**.
2. Parsing is deterministic and local — no AI provider is required and no data
   leaves the machine.
3. The **review panel opens automatically** and shows:
   - professional summary, current designation, total experience;
   - **employment history** in chronological order: company, designation, start/end
     dates, current flag, location, responsibilities, achievements, technologies,
     projects, metrics;
   - skills, education, certifications, awards, languages, publications.
4. The original file is stored encrypted and is **never modified** by parsing,
   re-parsing or tailoring. **Download original** returns it byte-for-byte.

**What it handles:** multi-page PDFs, DOCX tables, 2/3-line headers,
`Title | Company | Date`, `Company — Title — Date`, bullets (`• - – — ▪ ●`),
and dates like `Jan 2019 – Feb 2022`, `01/2019-02/2022`, `2019-01-15 - 2022-02-28`,
`2019`, `Present`/`Current`/`Till Date`.

**Known limit:** scanned/image-only PDFs are not OCR'd — they yield an empty
result rather than invented text.

---

## 7. Correct employment history

In the review panel:

- **Edit** any field: company, designation, start/end date, current role,
  location, and the bullet lists. Dates must be `YYYY` or `YYYY-MM`; an end date
  before the start date is rejected.
- **Save employment** — corrections persist and are **also mirrored into your
  Profile's work history** (so matching, the completion indicator and résumé
  generation see them).
- **Re-parse** — re-runs extraction on the stored original. Sections that no
  longer exist in the document are removed; your original file is untouched.
- Total experience is computed from non-overlapping verified ranges and the UI
  shows the calculation; unknown dates are flagged, never guessed.

---

## 8. Edit your Profile

**Sidebar → My Profile** (`/profile`).

- Personal and contact details, headline, summary, total experience.
- Employment history (add/delete; résumé-review corrections appear here),
  skills, education, certifications.
- Preferred job titles and locations, salary expectations (INR/year), work
  preferences (employment types, seniority, max job age, remote).
- Résumé documents list and a **profile completion** bar.
- **Edit → Save changes** (success banner) or **Cancel changes** (restores the last
  saved values). Validation messages appear next to the top banner, which scrolls
  into view; the first invalid field is focused.

Profile data is stored server-side and survives refresh, logout and login. A
brand-new account starts **empty** — nothing is fabricated for you.

---

## 9. Discover jobs

**Sidebar → Discover Jobs** (`/jobs`).

- Search by keyword and filter by location, remote/on-site/hybrid, experience,
  salary, employment type, seniority, skills, technology stack and posting age.
- Open a job to see its source, posted date, description and your **match**:
  overall score, skills/experience/location sub-scores, matched and missing
  skills, and an explanation.
- **Save** jobs (Saved Jobs page) and mark applications.
- Duplicate postings are detected with evidence and never merged automatically.
- Your recent searches are recorded in search history.

> JobPilot does not scrape job boards. Jobs come from what you import into the
> local registry (and any source connectors you configure). The shipped release
> includes a dev-only seed script for local testing.

---

## 10. Tailor a résumé for a job

1. On **Discover Jobs**, open a job and choose **Tailor résumé**, or go to
   **My Résumés → Tailor with AI** and paste the job title/description.
2. Click **Generate tailored version**. This uses the provider/model routed to
   *Résumé tailoring*; the result shows which provider/model answered.
3. Review the draft. **Save as tailored version** stores it with a name and the
   source job.
4. **Compare with master** shows the section diff and any **factual warnings**
   (a new employer, title, degree, certification, number or date that is not in
   your master résumé). Nothing is auto-accepted.
5. Download the tailored output (JSON / ATS-friendly `.txt`) or the saved version.

JobPilot never invents employers, skills, education, certifications or metrics in
a tailored résumé.

---

## 11. Generate cover letters

**Sidebar → Cover Letters**, or from a job.

1. Pick a job, confirm the company and title, and click **Generate**.
2. The letter is grounded in that job and **your** profile/work history; it is
   routed through the provider/model you chose for *Cover letters*.
3. Edit the text, copy it, or download `.txt`. Letters are stored per job, so
   generating for a second job creates a separate letter.

---

## 12. Use Chrome autofill

1. Build (or use the shipped `dist`) extension: `cd apps/extension; npm run build`.
2. In Google Chrome: `chrome://extensions` → **Developer mode** → **Load
   unpacked** → select `apps/extension/dist`.
3. Open the extension and sign in to your local JobPilot backend
   (`http://127.0.0.1:8000`).
4. **Sync profile** so the extension has your data.
5. Open an application form (start with a local test fixture — the release ships
   synthetic forms), click **Autofill**: detected fields are populated and
   highlighted.
6. **Review every field.** Sensitive fields require an explicit approval step.
7. **Submit the application yourself.** The extension has no submit action; a
   safety test asserts no submission is ever triggered, and no CAPTCHA,
   authentication or anti-bot control is bypassed.

---

## 13. Track applications

**Sidebar → My Applications** (`/applications`):

- Add an application from a job (status, dates, notes).
- Move it through the pipeline (applied → interview → offer / rejection).
- Events and statistics feed **Analytics** (`/analytics`): jobs discovered, saved,
  applications, interviews, offers, rejections, conversion rates.
- Nothing is submitted automatically; you record what you did.

---

## 14. Interview preparation and analytics

- **Interview Preparation** (`/interview`): job-specific questions and prep notes,
  persisted per job.
- **Mock interview** (`/interview/mock`): a deterministic rubric to practise
  answers (not AI-scored).
- **Career assistant** (`/assistant`): asks the model routed to *Career
  assistant* using your profile and a job description.
- **Notifications** (`/notifications`) and **Automation** (`/automation`): job
  alerts with deduplication and user-controlled scheduling.
- **Analytics** (`/analytics`) and **Dashboard** (`/overview`).

---

## 15. Privacy, safety and troubleshooting

**Privacy**
- Résumé files are stored encrypted; API keys are encrypted with AES-256-GCM and
  never returned to the browser.
- With a local provider (Ollama), nothing leaves your machine.
- A hosted provider receives your text **only** if you configured it *and*
  explicitly consent on the action.
- The AI usage table never contains your keys.

**Safety**
- No automatic application submission. No CAPTCHA/anti-bot bypass.
- No paid service is activated by the app.

**Troubleshooting**

| Symptom | Fix |
|---|---|
| “No AI provider is enabled…” (409) | AI Settings → add or enable a provider, or set a default |
| “The provider selected for … is disabled or deleted” (409) | Reassign that task in Per-task routing, or re-enable the provider |
| “The API key was rejected.” | Re-enter the key; check it belongs to that provider |
| “Could not reach …” | Check the Base URL, that the local server is running, and HTTPS for remote hosts |
| “Loopback provider endpoints are disabled in this deployment” | Set `AI_ALLOW_LOOPBACK_PROVIDERS=true` for a local-only deployment |
| Résumé parsed no employment | Check the section heading (e.g. “WORK EXPERIENCE”); open the file’s text, then correct manually |
| PDF is a scan | OCR is not bundled; use a text-based PDF |
| Profile looks empty | It is: JobPilot does not fabricate data. Fill it in, or import from a parsed résumé |

**Where data lives:** the backend database (`backend/data/` or your configured
`DATABASE_URL`), encrypted résumé artifacts, and `backend/.env` for server
settings. Back these up before upgrading.
