# 04 — MFA IMPLEMENTATION

## Status: NOT IMPLEMENTED — documented blocker (no insecure partial implementation)

## Safe design (for the next phase)

1. Migration: `user_mfa` table (`user_id`, `totp_secret_encrypted`, `enabled`, `recovery_hashes`, `last_used_step`, timestamps).
2. Enrollment: authenticated `POST /auth/mfa/enroll` returns a TOTP provisioning URI (QR rendered client-side); secret encrypted with the existing encryption layer; not logged.
3. Confirmation: `POST /auth/mfa/verify-enrollment` requires a valid TOTP before `enabled=true`; generate 10 single-use recovery codes (hashed with bcrypt/argon2, shown once).
4. Login: after password verification, if MFA is enabled return `{mfa_required: true, challenge_token}` instead of the access token; `POST /auth/mfa/challenge` verifies TOTP or a single-use recovery code and only then issues the JWT.
5. Brute force: per-user challenge counter with exponential backoff and lockout, independent of the login limiter.
6. Disable: requires password **and** a current TOTP/recovery code; existing sessions are not silently broken.
7. Recovery: single-use code consumption is atomic; re-enrollment invalidates old codes.

## Why not shipped now

No MFA model/table or migration exists; implementing it safely requires a schema change, encryption handling and a full login-flow change plus regression tests. Shipping a partial version would risk lockouts or insecure token handling, which the task explicitly forbids.

## Classification

**Implemented:** none. **Tested:** none. **Blocked/Not executed:** full MFA workflow. **Future:** as designed above.
