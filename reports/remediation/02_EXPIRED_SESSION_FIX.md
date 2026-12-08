# 02 — EXPIRED-SESSION FIX

**Defect:** `S04_expired_token_redirects` failed intermittently (31/32; 1/10 in isolation).
**Root cause:** expiry handling depended on React state/effect ordering, so a redirect could be decided before the expiry reason was recorded.
**Status:** fixed and verified — **20/20** consecutive isolated runs and **10/10** lifecycle cases.

---

## 1. Root cause analysis

Before the fix, three independent mechanisms could decide where an expired user goes:

1. `AuthProvider`'s bootstrap `setTimeout(0)` effect read the token, detected expiry, called `markExpiredSession()` (a module boolean), cleared storage, and set `expiredRedirect` React state.
2. `useRequireAuth` (and a second provider effect) redirected when `ready && !user`, using `auth.expiredRedirect` **state** plus the URL query.
3. The API layer's 401 handler redirected too, computing `hadToken` from `getToken()` **or** the module boolean.

The race: page data effects fire before the provider's bootstrap timer. A 401 could therefore be classified while storage had already been cleared and the module boolean was not yet (or no longer) set, yielding `/login?next=…` and overwriting the `/login?reason=expired` redirect. Whether the final URL kept `reason=expired` depended on which of three navigations landed last — hence ~10 % non-determinism.

The session was always cleared; only the reason marker was lost.

## 2. Design: one synchronous, durable state machine

The fix removes React state from the correctness path.

**`frontend/src/lib/api.ts`**

- `isTokenExpired(token)` moved here (single implementation).
- `EXPIRED_KEY = "jobpilot_session_expired"` — a per-tab durable marker.
- `markExpiredReason()`, `hasExpiredReason()`, `clearExpiredReason()`, `isExpiredSession()`.
- **`getToken()` now purges an expired token and writes the marker synchronously on first read.** Every caller (bootstrap, guard, request interceptor) therefore reaches the same conclusion before any redirect decision.
- On 401 (excluding `/auth/login`), the handler marks the reason, sets the in-memory flag, clears the session, and dispatches with `hadToken` computed from the durable marker. Concurrent 401s are idempotent.
- `storeSession()` clears the marker (a fresh login resets the state).

**`frontend/src/lib/auth.tsx`**

- Bootstrap: `getToken()` (may purge+mark) → if `hasExpiredReason()` set `expiredRedirect`, else restore the user.
- Guard and provider redirect compute `reason = expiredRedirect || hasExpiredReason()` — no ordering dependency.
- `signIn()` clears both marker and flag; `signOut()` clears both, so explicit logout is distinguishable and never shows the expired notice.

**`frontend/src/app/login/page.tsx`**

- Shows the expired notice when the query has `reason=expired` **or** the durable marker is present, so a refresh keeps the message without a redirect loop.

### Transition table

| Situation | Token | Marker | Destination |
|---|---|---|---|
| Anonymous visit | absent | absent | `/login?next=<path>` |
| Expired / malformed / unverifiable token | purged | **set** | `/login?reason=expired&next=<path>` |
| 401 with a token or marker | purged | **set (idempotent)** | `/login?reason=expired&next=<path>` |
| Explicit logout | purged | **cleared** | `/login` (no expired notice) |
| Successful login | replaced | **cleared** | target page |
| Invalid credentials | unchanged (none) | unchanged | inline error only |

No timeouts, retries, or weakened validation were introduced. `isTokenExpired` still rejects malformed tokens, and the backend still rejects tampered/expired/revoked tokens with 401.

## 3. Evidence

### 3.1 Focused probe — 20 consecutive iterations

```powershell
$env:ITERATIONS="20"; node tmp\audit-independent\s04_probe.mjs
```

| Metric | Before | After |
|---|---:|---:|
| `reason=expired` | 9/10 | **20/20** |
| Token cleared | 10/10 | 20/20 |
| Exit code | 1 | **0** |

Log: `tmp/remediation/s04_20x.json` (`reasonExpired=20`, `failed=0`).

### 3.2 Authentication lifecycle suite (new)

`scripts/auth_lifecycle_regression.mjs` — 10 real-browser cases, production build, Chrome 158:

| # | Case | Result |
|---|---|---|
| 1 | Expired token → redirect + notice + token cleared | PASS |
| 2 | Structurally invalid token → expired redirect, never a session | PASS |
| 3 | Well-formed future token with bad signature → rejected, cleared | PASS |
| 4 | Concurrent expired API requests keep `reason=expired` | PASS |
| 5 | Two refreshes of the login page — no loop, notice retained | PASS |
| 6 | Navigation to another protected page while expired | PASS |
| 7 | Explicit logout — marker cleared, no expired notice | PASS |
| 8 | Successful re-login clears state and survives refresh | PASS |
| 9 | Session cleanup — token/user gone, marker retained | PASS |
| 10 | Two independent tabs both expire correctly | PASS |

**10/10 passed, exit 0.** Log: `tmp/remediation/auth_lifecycle.log`; JSON: `tmp/remediation/auth_lifecycle.json`.

### 3.3 Full E2E

Three consecutive full-suite runs are recorded in `06_REGRESSION_TEST_RESULTS.md`; each includes `S04`.

## 4. Files changed

| File | Change |
|---|---|
| `frontend/src/lib/api.ts` | durable expiry marker; synchronous purge in `getToken()`; idempotent 401 classification |
| `frontend/src/lib/auth.tsx` | bootstrap/guard/handler read the durable marker; login/logout clear it |
| `frontend/src/app/login/page.tsx` | expired notice from query **or** marker |
| `scripts/auth_lifecycle_regression.mjs` | **new** 10-case regression suite |

No backend authentication logic changed; token validation, revocation and expiry enforcement are untouched.
