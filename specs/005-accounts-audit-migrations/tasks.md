# Tasks: Analyst Accounts, Audit Trail and Database Migrations

## Phase 1: Migrations (US3)

- [x] T501 Tests: migrated schema equals models; legacy 004 database is stamped and upgraded with rows kept
- [x] T502 Alembic in the package (`sentinel/migrations`), baseline `0001` (004 schema), runner used at startup

## Phase 2: Accounts and audit (US1, US2)

- [x] T503 Tests: roles (one per forbidden action), deactivation, isolation, demo rule, `decided_by`, audit entries, append-only, no secrets in details
- [x] T504 Migration `0002`: `analysts`, `audit_events`, `alerts.decided_by`
- [x] T505 Principal-based auth, role checks, analyst endpoints, `/v1/me`, audit writes, `/v1/audit`

## Phase 3: CI and dashboard (US4)

- [x] T506 CI job on PostgreSQL 16; test database URL configurable. Full suite run on PostgreSQL 16 locally (Docker on Windows): 145 passed, 1 skipped. The workflow file could not be written remotely (the device protects .github/workflows); it must be added by the repository owner.
- [x] T507 Dashboard: signed-in actor, decided by, recent activity (admins)

## Phase 4: Verify

- [x] T508 Adversarial checklist against local Docker (PostgreSQL): 24 checks, 0 failures (first run had 3 failures caused by the script itself: the test purchase belonged to a customer without history, scored below the threshold and opened no alert; fixed the setup, not the product). Legacy upgrade checked on the real 004 volume: stamped 0001, upgraded to 0002, 344 transactions and 18 alerts kept.
- [x] T509 README updated; merged to `main` after CI green on SQLite plus the full PostgreSQL 16 run on Docker (the PostgreSQL CI job waits for the workflow file to be added by the owner). Public demo verified 2026-12-01: migrations applied, `/v1/me` ok, demo cannot create accounts or change the threshold (403), audit cannot be modified (405), sample load 16 s (413 transactions, 22 alerts), investigate and decide recorded in the audit trail with the actor.
- [x] T510 Reproducible PostgreSQL run without CI: `docker-compose.test.yml` (the CI workflow file cannot be changed from this environment); README documents manual deploys and SQLite-only CI as known limitations.
