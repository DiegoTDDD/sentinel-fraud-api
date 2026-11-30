# Implementation Plan: Fraud Scoring Core

**Branch**: `001-fraud-scoring-core` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/001-fraud-scoring-core/spec.md`

## Summary

A FastAPI service that authenticates tenants by API key, validates and stores transactions, computes per-customer behavioural features from the tenant's own history, scores them with a LightGBM model, explains each score with native SHAP contributions (`pred_contrib`) plus rule hits, and opens alerts above a per-tenant threshold. A seeded generator produces labelled synthetic transactions used to train and evaluate the model.

## Technical Context

**Language/Version**: Python 3.11+ (developed on 3.13)
**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2.0, LightGBM, scikit-learn (metrics/split), pandas, numpy
**Storage**: SQLite for local development and tests; PostgreSQL in deployment (same SQLAlchemy models, URL via `SENTINEL_DATABASE_URL`)
**Testing**: pytest with FastAPI `TestClient`, in-memory SQLite per test
**Target Platform**: Linux container
**Project Type**: web-service (API); dashboard arrives in feature 003
**Performance Goals**: p95 < 150 ms single scoring
**Constraints**: deterministic training per seed; no personal data; free-tier friendly
**Scale/Scope**: thousands of transactions per minute, tens of tenants

## Constitution Check

| Principle | How this plan complies |
|-----------|------------------------|
| I. Product, not notebook | All logic in the `sentinel` package, exposed by the API and CLI |
| II. Test-first | Tests for features, scoring, alerts, decisions and isolation written before code; model quality floor test (SC-001) |
| III. Tenant isolation | Every query filters by `tenant_id` from the authenticated key; dedicated isolation tests |
| IV. Explainable | SHAP contributions mapped to plain-language reasons; rule hits added |
| V. Reproducible | Seeded generator, fixed-seed training, `model_card.json` with version and metrics |

Result: PASS, no violations.

## Design Decisions

- **Model**: LightGBM binary classifier. Chosen over scikit-learn's HistGradientBoosting because it gives per-row SHAP values natively (`pred_contrib=True`) without adding the `shap` dependency.
- **Features** (shared code for training and serving, avoiding training/serving skew): `amount_log`, `amount_to_customer_avg`, `tx_count_24h`, `amount_sum_24h`, `seconds_since_last_tx`, `is_night`, `is_new_merchant_category`, `is_foreign_country`, `channel_ecommerce`, `mcc_risk` (risk prior per merchant category).
- **Feature history**: at serving time the history is the tenant's stored transactions for that customer; during training it is computed over the generated stream in timestamp order. The same function computes both.
- **Risk levels**: low < 0.4 ≤ medium < tenant threshold ≤ high.
- **API keys**: stored as SHA-256 hashes; plaintext returned once at tenant creation (CLI).
- **Idempotency**: unique constraint on `(tenant_id, external_id)`; a duplicate returns the stored result.

## Project Structure

### Documentation (this feature)

```text
specs/001-fraud-scoring-core/
├── spec.md
├── plan.md
├── contracts/api.md
└── tasks.md
```

### Source Code (repository root)

```text
src/sentinel/
├── config.py          # settings from environment
├── db.py              # engine, session, Base
├── models.py          # Tenant, Transaction, Alert (SQLAlchemy)
├── schemas.py         # Pydantic request/response models
├── security.py        # API key hashing and tenant dependency
├── features.py        # behavioural feature computation (shared)
├── synthetic.py       # seeded data generator with fraud patterns
├── ml.py              # train, evaluate, load, score + explain
├── services.py        # scoring workflow, alerts, decisions
├── api.py             # FastAPI app and routes
└── cli.py             # generate data, train, create tenant
tests/
├── conftest.py
├── test_features.py
├── test_synthetic.py
├── test_model_quality.py
├── test_api_scoring.py
├── test_alerts.py
└── test_isolation.py
```

**Structure Decision**: single Python package with a `src/` layout; the web dashboard will be a separate `web/` folder in feature 003.

## Complexity Tracking

None.
