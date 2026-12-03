# Feature Specification: Analyst Sign-in with Email and Password

**Feature Branch**: `007-analyst-sign-in`
**Created**: 2026-12-03
**Status**: Clarified
**Input**: "It is something very incredible and complex, it can't be finished this fast." A review against what a large bank or fintech would expect before buying put this first: analysts sign in by pasting an API key. Keys are for machines; people need an email, a password they chose, sessions that expire, protection against password guessing, and an admin who can invite, reset and remove them.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Invite an analyst (Priority: P1)

An admin invites a colleague by name, email and role. Sentinel returns a one-time setup link (valid 72 hours). The colleague opens it, chooses a password and is signed in. The link cannot be used twice.

**Independent Test**: Admin creates an analyst with an email; the setup token sets a password once; a second use returns 400; an expired token returns 400.

### User Story 2 - Sign in and out (Priority: P1)

An analyst signs in with email and password and gets a session. The session ends after 60 minutes without activity or 12 hours after sign-in, whichever comes first, and on sign-out. All API routes accept the session exactly as they accept a key, with the analyst's own role.

**Independent Test**: Login returns a session token; `/v1/me` with `Authorization: Bearer` shows the analyst; after logout, or past either expiry, the token gets 401.

### User Story 3 - Resist password guessing (Priority: P1)

Five failed sign-ins for one email within 15 minutes block further attempts for that email for 15 minutes (429 with Retry-After), whether or not the account exists. Wrong email, wrong password, inactive account and account without a password all get the same 401 message, so the response does not reveal which emails have accounts.

**Independent Test**: Five wrong passwords then the right one: 429. Same sequence for an unknown email: 429 too. Messages for unknown email and wrong password are identical.

### User Story 4 - Admin control (Priority: P2)

An admin resets an analyst's password (old password stops working, open sessions end, a new setup link is issued) and deactivating an analyst ends their sessions at once. Sign-ins, failed sign-ins on real accounts, sign-outs, password set and reset are in the audit trail.

### User Story 5 - The app uses it (Priority: P1)

The web and Android app open on an email and password form, with "Try the demo" and a link to sign in with an API key for integrations. The setup link opens a "choose your password" screen. Admins manage the team (invite, copy setup link, reset, deactivate) from the account area.

### Edge Cases

- Email is case-insensitive and unique across all tenants (sign-in does not ask for a tenant).
- The demo tenant cannot invite analysts (shared tenant, same rule as settings).
- Passwords: 12 to 128 characters, not one of the common passwords on a bundled list, not containing the email's name part.
- The setup token travels in the URL fragment (`#/setup/<token>`), which browsers do not send to the server or write to access logs.
- Tokens, passwords and emails never appear in the audit details; failed-attempt records store only a hash of the email.
- A request carrying both a key and a session is rejected (400) rather than guessing which identity is meant.

## Requirements *(mandatory)*

- **FR-701**: Analyst accounts may have an email (unique, stored lower-case) and a password hash. Accounts without an email keep working with their key.
- **FR-702**: Passwords are hashed with scrypt (N=2^14, r=8, p=1, 16-byte salt) from the Python standard library; hashes record their parameters so they can be raised later.
- **FR-703**: Setup tokens: 256-bit random, stored as SHA-256, single use, 72-hour expiry. Issued on invite and on reset.
- **FR-704**: Sessions: 256-bit random bearer token stored as SHA-256; idle expiry 60 minutes, absolute expiry 12 hours; revoked on logout, password reset, password change through setup, and deactivation.
- **FR-705**: Failed sign-ins recorded per SHA-256 of the email; 5 within 15 minutes block that email for 15 minutes (429, `Retry-After`). A successful sign-in clears the record.
- **FR-706**: Unknown email, wrong password, inactive account and account without a password return the same 401 body, and unknown emails still run one scrypt hash so timing is similar.
- **FR-707**: Routes: `POST /v1/auth/login`, `POST /v1/auth/logout`, `POST /v1/auth/setup-password`, `POST /v1/analysts/{id}/reset-password` (admin). `POST /v1/analysts` accepts an optional email and then returns a `setup_token`.
- **FR-708**: Audit actions `auth.login`, `auth.login_failed`, `auth.logout`, `auth.password_set`, `analyst.password_reset`, with no secrets in details.
- **FR-709**: Migration 0003 adds the columns and tables; databases at 0002 upgrade in place.
- **FR-710**: Web app: email and password sign-in, API-key sign-in as a secondary option, setup screen, team management for admins. The session token is kept in sessionStorage and cleared on sign-out or 401.

## Clarifications

### Session 2026-12-03

Decided by the implementer, as the owner asked for technical decisions to be made without asking.

- Q: Email unique per tenant or globally? → A: Globally, so sign-in needs only email and password.
- Q: Who chooses the first password? → A: The analyst, through a one-time setup link. Admins never see or set passwords.
- Q: Lockout store? → A: The database (a `login_failures` table), so it survives restarts and works with several instances. In-memory counting was rejected for that reason.
- Q: Password hashing library? → A: `hashlib.scrypt` from the standard library; no new dependency. Argon2 would need a compiled package.
- Q: Session lifetimes? → A: 60 minutes idle and 12 hours absolute, matching a fraud-desk shift; the installed app asks again after that.
- Q: Should the shared demo get a demo password login? → A: No. A public password on a shared account invites lockout abuse that would break the demo for everyone; the demo keeps its button.
- Q: Multi-factor authentication and SSO (SAML/OIDC)? → A: Out of scope for 007; listed as known limitations.

## Success Criteria

- **SC-701**: A new analyst goes from invite to a working session without anyone handling a key.
- **SC-702**: No test or log output contains a password, setup token or session token in clear.
- **SC-703**: The full suite passes on SQLite and PostgreSQL, including migration 0002 → 0003 with existing data.
