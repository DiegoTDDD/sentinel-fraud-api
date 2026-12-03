# Implementation Plan: Analyst Sign-in (007)

## Technical context

Python 3.11, FastAPI, SQLAlchemy 2, Alembic, static web app. No new runtime dependency.

## Constitution check

- I Product, not notebook: new routes documented in OpenAPI and used by the app. ✔
- II Test-first: authentication decides access, so every rule (expiry, lockout, single-use tokens, role) gets a failing test first. ✔
- III Tenant isolation: sessions resolve to the analyst's tenant; reset and deactivate are scoped to the admin's tenant; tests cover cross-tenant attempts. ✔
- IV–VI: unaffected.

## Design

- `security.py`: `hash_password`, `verify_password` (scrypt, constant-time compare), `generate_token(prefix)`, `hash_token`, password policy check with a bundled list of common passwords (`common_passwords.txt`).
- `models.py`: `Analyst.email`, `Analyst.password_hash`, `Analyst.password_set_at`; `AuthToken(id, analyst_id, kind 'session'|'setup', token_hash, created_at, expires_at, last_used_at, revoked_at)`; `LoginFailure(id, email_hash, created_at)`.
- `auth.py` (new service module): `issue_setup_token`, `set_password_with_token`, `login`, `logout`, `principal_by_session`, `reset_password`, `revoke_all`. Raises `AuthError(status, message, retry_after)`.
- `api.py`: `get_principal` accepts `X-API-Key` or `Authorization: Bearer`; both present → 400. New routes under `/v1/auth`.
- Migration `0003_analyst_sign_in`.
- Web: sign-in form (email, password) with API-key mode, setup screen at `#/setup/<token>`, team panel in Overview for admins plus a link in the account sheet.

## Risks

- Clock: expiry uses UTC `utcnow()`; tests move time by patching `sentinel.auth.utcnow`.
- SQLite returns naive datetimes; comparisons use naive UTC throughout, matching existing models.
