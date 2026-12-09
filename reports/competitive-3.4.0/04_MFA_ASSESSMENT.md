# 04 — MFA REASSESSMENT

## Decision: NOT IMPLEMENTED (safe deferral, documented)

| Requirement | Feasibility now |
|---|---|
| Schema (`user_mfa` table, encrypted secret, recovery hashes) | Needs a new migration; not present |
| Enrollment + verification flow | Requires login-flow change (challenge token) |
| Recovery codes (single-use, hashed) | Requires new crypto/storage |
| Brute-force protection for challenges | Requires new limiter scope |
| Session compatibility | Must not invalidate existing sessions |

Implementing a partial version would risk lockouts and insecure token handling, which the task forbids. 3.4.0 keeps MFA **optional/unavailable**, with the safe design recorded in `reports/competitive-3.3.0/04_MFA_IMPLEMENTATION.md`.

**Classification:** Not executed (deliberate). **Risk acceptance:** MFA remains an open enhancement, not a regression.
