# Tasks: Fraud Scoring Core

**Input**: Design documents from `/specs/001-fraud-scoring-core/`
**Prerequisites**: plan.md, spec.md, contracts/api.md
**Tests**: Required by the constitution (Principle II). Test tasks come before their implementation.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Create `pyproject.toml` (package `sentinel`, src layout, dependencies, ruff and pytest config)
- [x] T002 [P] Create `.gitignore`, `.env.example`, `Makefile`
- [x] T003 [P] Create `src/sentinel/config.py` with settings from environment

## Phase 2: Foundational

- [x] T004 Create `src/sentinel/db.py` and `src/sentinel/models.py` (Tenant, Transaction, Alert)
- [x] T005 [P] Create `src/sentinel/schemas.py` per contracts/api.md
- [x] T006 [P] Create `src/sentinel/security.py` (key hashing, tenant dependency)
- [x] T007 Write `tests/test_features.py` (history window, ratios, night, new category)
- [x] T008 Implement `src/sentinel/features.py` until T007 passes
- [x] T009 Write `tests/test_synthetic.py` (determinism, fraud rate, schema)
- [x] T010 Implement `src/sentinel/synthetic.py` until T009 passes
- [x] T011 Write `tests/test_model_quality.py` (SC-001 floor, determinism, explanations)
- [x] T012 Implement `src/sentinel/ml.py` (train, evaluate, save, load, score, explain) until T011 passes
- [x] T013 Implement `src/sentinel/cli.py` (generate, train, create-tenant)

**Checkpoint**: data, features and model work offline.

## Phase 3: User Story 1 - Score a transaction (P1) 🎯 MVP

- [x] T014 [US1] Write `tests/test_api_scoring.py` (auth, validation, score shape, idempotency, bulk)
- [x] T015 [US1] Implement scoring workflow in `src/sentinel/services.py`
- [x] T016 [US1] Implement `src/sentinel/api.py` health and scoring routes

## Phase 4: User Story 2 - Alerts (P2)

- [x] T017 [US2] Write `tests/test_alerts.py` (threshold, no alert below, threshold update)
- [x] T018 [US2] Implement alert creation and tenant settings routes

## Phase 5: User Story 3 - Analyst review (P3)

- [x] T019 [US3] Extend `tests/test_alerts.py` (ordering, pagination, decision, 409)
- [x] T020 [US3] Implement alert listing, detail and decision routes

## Phase 6: User Story 4 - Tenant isolation (P1, cross-cutting)

- [x] T021 [US4] Write `tests/test_isolation.py` (lists, lookups by id, feature history)
- [x] T022 [US4] Fix any leak found by T021

## Phase 7: Polish

- [x] T023 [P] `Dockerfile` and `docker-compose.yml` (API + Postgres). Verified on Windows + Docker 29.6: compose builds, Postgres healthy, scoring and alerts work end to end; model version reproduced identically (lgbm-v1-s42-88fcf4cd)
- [x] T024 [P] GitHub Actions CI (ruff + pytest)
- [x] T025 [P] README (EN + PT) with quickstart, architecture and model card
- [x] T026 Latency check for SC-002 (p50 6.5 ms, p95 8.7 ms, p99 11.2 ms over 300 requests)

## Phase 8: Public demo

- [x] T027 Write `tests/test_demo.py` (demo tenant created from env, idempotent on restart, `/` redirects to docs)
- [x] T028 Implement demo tenant bootstrap and root redirect until T027 passes
- [x] T029 [P] Honour `PORT` in the Docker image; add `render.yaml` blueprint
- [x] T030 Deploy to Render and verify the public URL end to end; publish the demo key in the README (live at https://sentinel-fraud-api-3ixu.onrender.com, verified 2026-11-30)

## Dependencies & Execution Order

Setup → Foundational → US1 → US2 → US3; US4 tests run after US3 but isolation is enforced from T006 onward. Polish last.
