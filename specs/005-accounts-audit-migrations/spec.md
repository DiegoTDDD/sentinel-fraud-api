# Feature Specification: Analyst Accounts, Audit Trail and Database Migrations

**Feature Branch**: `005-accounts-audit-migrations`
**Created**: 2026-12-01
**Status**: Clarified
**Input**: "See what can be improved." Addresses three limitations declared after the 004 review: no migrations, a single key per tenant with no record of who decided what, and CI that only ran on SQLite.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Named analysts with roles (Priority: P1)

A tenant admin creates analyst accounts, each with its own key and a role (`analyst` or `admin`). Analysts work alerts; only admins change settings, policies and accounts. Deactivated analysts lose access immediately.

**Independent Test**: Admin creates an analyst; the analyst can list, investigate and decide alerts, and gets 403 on settings, policies and account management; after deactivation the key gets 401.

### User Story 2 - Audit trail (Priority: P1)

Every decision, investigation, threshold change, policy upload or deletion, account change and sample-data load is recorded with who did it, when, and what changed. Admins can read the trail; nobody can edit it through the API. Each decided alert shows who decided it.

**Independent Test**: An analyst decides an alert; the alert shows `decided_by`; the audit trail lists the decision with the analyst's name, oldest entries never change.

### User Story 3 - Schema changes without losing data (Priority: P1)

The service upgrades the database schema at startup with versioned migrations. A database created by an earlier version (tables but no migration history) is recognised and upgraded in place.

**Independent Test**: A database at the 004 schema with data is upgraded to the 005 schema; existing rows survive; the migrated schema matches the models exactly.

### User Story 4 - CI on PostgreSQL (Priority: P2)

CI runs the full test suite on SQLite and on PostgreSQL.

### Edge Cases

- An analyst key equal to another key is impossible (random 256-bit keys, unique hash constraint).
- The demo tenant cannot create analysts (shared tenant, same rule as settings).
- An admin cannot deactivate the tenant key itself (it is not an analyst account).
- Audit details never contain API keys or note text beyond 200 characters.

## Requirements *(mandatory)*

- **FR-501**: `POST /v1/analysts` (admin) creates an account and returns its key once; `GET /v1/analysts` lists accounts without keys; `DELETE /v1/analysts/{id}` deactivates.
- **FR-502**: Authentication accepts the tenant key (acting as `admin`, actor name `tenant-admin`) or an active analyst key; `GET /v1/me` returns the actor and role.
- **FR-503**: Role `analyst` may read alerts, transactions, stats and policies, investigate and decide; may not score transactions, change settings, manage policies or accounts, load sample data, or read the audit trail.
- **FR-504**: Alerts store `decided_by`; the alert API returns it.
- **FR-505**: An append-only `audit_events` table records actor, role, action, target and details; `GET /v1/audit` (admin) lists newest first with pagination.
- **FR-506**: Startup applies Alembic migrations (`upgrade head`); a database with tables but no `alembic_version` is stamped at the baseline revision first.
- **FR-507**: A test asserts the migrated schema has no differences from the SQLAlchemy models.
- **FR-508**: CI runs the suite against PostgreSQL 16 as well as SQLite.
- **FR-509**: The dashboard shows who is signed in, who decided each decided alert, and (for admins) the recent activity from the audit trail.

## Success Criteria *(mandatory)*

- **SC-501**: All role rules covered by tests (one test per forbidden action for `analyst`).
- **SC-502**: Upgrade from the 004 schema keeps every existing row.
- **SC-503**: Suite green on SQLite and PostgreSQL in CI before merging to `main`.

## Adversarial checklist (run before calling this done)

1. Analyst key tries every admin endpoint.
2. Deactivated key tries any endpoint.
3. Analyst of tenant A reads or decides tenant B's alerts.
4. Demo visitor creates an analyst account (would leak a private key holder into the shared demo).
5. Audit trail: try to modify or delete via any HTTP method.
6. Upgrade a database that already has 004 tables and data.
7. Keys or full notes appearing in audit details.

## Clarifications

### Session 2026-12-01

- Q: Should analysts be able to score? → A: No. Scoring is a system integration done with the tenant key; least privilege for people.
- Q: Passwords and login screens? → A: Out of scope; analysts use personal API keys in the dashboard, like the tenant key today.
