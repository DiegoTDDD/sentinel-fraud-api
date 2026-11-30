# Sentinel

[![CI](https://github.com/DiegoTDDD/sentinel-fraud-api/actions/workflows/ci.yml/badge.svg)](https://github.com/DiegoTDDD/sentinel-fraud-api/actions/workflows/ci.yml)

**Multi-tenant fraud detection API that scores card transactions in milliseconds and explains every decision in plain language.**

[Português abaixo](#português)

## Live demo

**API docs:** https://sentinel-fraud-api-3ixu.onrender.com/docs  
**Demo API key:** `demo-sentinel-2026` (click *Authorize* in the docs, paste the key, then try `POST /v1/transactions/score`)

Runs on Render's free tier: the first request after a quiet period can take about a minute while the service wakes up, and demo data resets on restart (all data is synthetic).

Sentinel is a SaaS backend for fraud teams. Client companies (tenants) send card transactions; Sentinel computes behavioural features from that customer's own history, scores the risk with a gradient-boosted model, explains the score with per-transaction SHAP contributions, and opens alerts for analysts above a threshold each tenant controls. Analysts review alerts and record decisions through the same API.

This repository is the first feature (`001-fraud-scoring-core`). Next on the roadmap: RAG over compliance policies with an investigator agent (002) and the analyst dashboard (003).

## Highlights

| | |
|---|---|
| **Explainable** | Every score ships with its top 3 reasons, derived from LightGBM's native SHAP values (`pred_contrib`). |
| **Multi-tenant** | Every query is scoped to the API key's tenant; isolation has dedicated tests. |
| **No training/serving skew** | One feature function runs over the synthetic stream at training time and over stored history at serving time. |
| **Honest evaluation** | Time-based 80/20 split, plus a deliberately hard "stealth" fraud pattern so metrics are not inflated. |
| **Reproducible** | Seeded data generator; model version hashes training parameters and a data fingerprint. |
| **Fast** | p95 of 8.7 ms per scoring request on a laptop (target: 150 ms). |
| **Tested** | 38 tests, written before the code (Spec Kit + TDD), including a model-quality floor that fails CI. |

## Architecture

```mermaid
flowchart LR
    Client[Tenant system] -->|X-API-Key| API[FastAPI /v1]
    API --> Auth[Tenant auth<br/>SHA-256 key hash]
    Auth --> Svc[Scoring service]
    Svc -->|customer history, same tenant| DB[(PostgreSQL / SQLite)]
    Svc --> Feat[Feature builder]
    Feat --> Model[LightGBM + SHAP]
    Model --> Svc
    Svc -->|score >= threshold| Alert[Alert queue]
    Analyst[Analyst] -->|list / decide| API
```

## Model card

Reference model `lgbm-v1-s42-88fcf4cd`, trained on 2,000 synthetic customers over 45 days (125k transactions).

| Metric (time-based holdout, 25k transactions) | Value |
|---|---|
| ROC-AUC | 0.994 |
| PR-AUC | 0.904 |
| Recall at 1% false-positive rate | 0.896 |
| Fraud rate in holdout | 1.7% |

**Fraud patterns in the generator:** card testing (bursts of small online charges), account takeover (large purchases in unusual categories, often abroad), high-risk spree (gambling and digital goods within hours) and stealth fraud (ordinary-looking purchases, intentionally hard to detect). Legitimate look-alikes are included on purpose: travellers, big one-off purchases, night owls and gamers with bursts of small digital purchases.

**Limitations:** the data is synthetic, so these numbers show the pipeline works end to end, not how the model would perform on a real portfolio. Real deployments need calibration on labelled production data and drift monitoring.

**Features:** amount (log, BRL), ratio to the customer's 30-day average, 30-day history size, count and sum in the last 24 h, time since previous transaction, night-time flag, new merchant category, foreign country, e-commerce channel, merchant-category risk prior.

## Quickstart

```bash
pip install -e ".[dev]"
sentinel train                       # trains and saves artifacts/model.joblib + model_card.json
sentinel create-tenant "Acme Bank"   # prints an API key once
make run                             # http://localhost:8000/docs
```

Score a transaction:

```bash
curl -X POST localhost:8000/v1/transactions/score \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"external_id":"tx-1","customer_id":"c1","amount":420,"currency":"USD",
       "merchant_category":"jewelry","channel":"ecommerce","country":"NG",
       "timestamp":"2026-11-30T03:10:00Z"}'
```

```json
{
  "transaction_id": 2,
  "external_id": "tx-1",
  "risk_score": 0.990136,
  "risk_level": "high",
  "reasons": [
    "Card-not-present (e-commerce) transaction",
    "Country differs from the customer's usual country",
    "Transaction at night (00:00 to 06:00)"
  ],
  "alert_id": 1,
  "model_version": "lgbm-v1-s42-88fcf4cd"
}
```

With Docker and PostgreSQL:

```bash
docker compose up --build
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness and active model version |
| POST | `/v1/transactions/score` | Score one transaction (idempotent on `external_id`) |
| POST | `/v1/transactions/score/bulk` | Score up to 500 transactions |
| GET | `/v1/transactions/{id}` | Fetch a scored transaction |
| GET | `/v1/alerts` | List alerts, highest risk first (`status`, `limit`, `offset`) |
| GET | `/v1/alerts/{id}` | Alert with its transaction and reasons |
| POST | `/v1/alerts/{id}/decision` | `confirmed_fraud` or `legitimate`, with a note |
| GET / PATCH | `/v1/tenant/settings` | Read or change the alert threshold |

Full contract: [`specs/001-fraud-scoring-core/contracts/api.md`](specs/001-fraud-scoring-core/contracts/api.md). Interactive docs at `/docs`.

## How it was built

Spec-driven with [GitHub Spec Kit](https://github.com/github/spec-kit): [constitution](.specify/memory/constitution.md) → [spec](specs/001-fraud-scoring-core/spec.md) (with clarifications) → [plan](specs/001-fraud-scoring-core/plan.md) → [tasks](specs/001-fraud-scoring-core/tasks.md) → implementation. Tests were written before each module.

## Project layout

```
src/sentinel/
  api.py         FastAPI app and routes
  services.py    scoring workflow, alerts, decisions (tenant-scoped)
  features.py    behavioural features shared by training and serving
  ml.py          training, evaluation, SHAP explanations, persistence
  synthetic.py   seeded generator with labelled fraud patterns
  models.py      SQLAlchemy entities
  schemas.py     request/response contracts
  cli.py         generate | train | create-tenant
tests/           38 tests: features, data, model quality, API, alerts, isolation
```

---

## Português

**Demo online:** https://sentinel-fraud-api-3ixu.onrender.com/docs (chave de demonstração `demo-sentinel-2026`; clique em *Authorize* e teste `POST /v1/transactions/score`). Roda no plano gratuito do Render: a primeira chamada depois de um tempo parado pode levar cerca de um minuto.

**API multi-tenant de detecção de fraude que pontua transações de cartão em milissegundos e explica cada decisão em linguagem simples.**

O Sentinel é o backend de um SaaS para times de prevenção a fraude. Empresas clientes enviam transações; o Sentinel calcula sinais de comportamento a partir do histórico daquele cliente, gera um score de risco com um modelo de gradient boosting, explica o score com valores SHAP por transação e abre alertas para analistas quando o score passa do limite que cada empresa define. Os analistas revisam e registram a decisão pela própria API.

**Destaques:** explicação das 3 principais razões de cada score; isolamento total entre empresas, com testes próprios; o mesmo código de features no treino e em produção; avaliação com divisão temporal e um padrão de fraude difícil de propósito, para não inflar as métricas; versão do modelo atrelada aos parâmetros e à impressão digital dos dados; p95 de 8,7 ms por requisição; 38 testes escritos antes do código.

**Métricas do modelo de referência** (holdout temporal com 25 mil transações): ROC-AUC 0,994, PR-AUC 0,904, recall de 89,6% com 1% de falso positivo. Os dados são sintéticos: os números mostram que o pipeline funciona de ponta a ponta, não o desempenho numa carteira real.

**Como rodar:** `pip install -e ".[dev]"`, depois `sentinel train`, `sentinel create-tenant "Acme Bank"` e `make run`. A documentação interativa fica em `http://localhost:8000/docs`.

**Próximas entregas:** RAG sobre políticas de compliance com agente investigador (002) e painel do analista (003).
