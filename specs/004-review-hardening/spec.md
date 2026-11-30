# Feature Specification: Review Hardening

**Feature Branch**: `004-review-hardening`
**Created**: 2026-11-30
**Status**: Implemented
**Input**: "Review everything; there cannot be errors." A full review of features 001 to 003 (coverage run, code read-through, targeted probes, abuse tests against the public demo).

## Findings

| # | Finding | Evidence | Severity |
|---|---------|----------|----------|
| F1 | Night-time signal computed in UTC while the model was trained on local time | A purchase at 22:00 in Brasília (`2026-11-30T22:00:00-03:00`) was stored as 01:00 and flagged `is_night=1`; synthetic legit activity peaks 11:00 to 15:00 local | High: shifts a model feature and the night typology by the client's UTC offset |
| F2 | Any public demo visitor can change the shared demo's threshold, upload arbitrary policy text and trigger unlimited seeding | Probe: `PATCH /v1/tenant/settings` 200, `POST /v1/policies` 201, 3 seeds of 80x21 accepted back to back | High for the public demo |
| F3 | Policy ESC-4.1 says a confirmed fraud in the last 90 days means P1; code escalated one level with no time window | `gather_evidence` counted every confirmed alert ever; `recommend` escalated P3 to P2 | Medium: dossier contradicts its own cited policy |
| F4 | Sample-data seeding was available to every tenant, including real ones | Route had no restriction | Medium |
| F5 | Dashboard stuck on "Opening the case file." if the API call failed | No error handling in `openCase` | Low |
| F6 | `/health` returned ok even when the database was unreachable | Health did not touch the database | Low |
| F7 | Policy title was interpolated into the LLM prompt's XML attribute without escaping | `title="{c.title}"` | Low |
| F8 | CLI had 0% test coverage | Coverage report | Low |

## Requirements

- **FR-401**: Transaction timestamps keep their UTC offset for feature computation: `is_night` uses the hour in the offset the client sent; storage stays UTC. A timestamp without offset or with `Z` is taken as given.
- **FR-402**: The investigator's night typology uses the stored `is_night` feature, not the stored UTC hour.
- **FR-403**: The demo tenant (from `SENTINEL_DEMO_API_KEY`) cannot change settings or upload or delete policies (403 with a clear message).
- **FR-404**: Sample-data seeding is allowed only for the demo tenant, or for any tenant when `SENTINEL_ALLOW_SAMPLE_DATA=true` (local development). Otherwise 403.
- **FR-405**: Seeding is limited to one call per tenant every 60 seconds (429 with `Retry-After`).
- **FR-406**: Escalation counts confirmed frauds for the customer in the 90 days before the transaction only; such a case is P1, matching ESC-4.1 and ESC-4.2.
- **FR-407**: The dashboard shows an error message when opening a case, loading the queue or the overview fails.
- **FR-408**: `/health` checks the database and returns 503 when it is unreachable.
- **FR-409**: Text placed in LLM prompt attributes is escaped.
- **FR-410**: CLI commands have tests.

## Out of scope (documented as known limitations)

- Database migrations (Alembic): schema changes currently rely on `create_all`, which adds new tables but not new columns.
- Named analyst accounts and roles; rate limiting beyond the seed endpoint; audit log.
- Real-data validation: the model is trained and evaluated on synthetic data only.
