# API Contract: Fraud Scoring Core (v1)

All endpoints except `/health` require `X-API-Key`. Base path: `/v1`.

| Method | Path | Purpose | Success | Errors |
|--------|------|---------|---------|--------|
| GET | `/health` | Liveness and active model version | 200 | – |
| POST | `/v1/transactions/score` | Score one transaction | 201 (new) / 200 (duplicate) | 401, 422 |
| POST | `/v1/transactions/score/bulk` | Score up to 500 transactions | 200 | 401, 422 |
| GET | `/v1/transactions/{id}` | Fetch a scored transaction | 200 | 401, 404 |
| GET | `/v1/alerts?status=open&limit=&offset=` | List alerts, highest risk first | 200 | 401 |
| GET | `/v1/alerts/{id}` | Alert with transaction and reasons | 200 | 401, 404 |
| POST | `/v1/alerts/{id}/decision` | Decide an alert | 200 | 401, 404, 409, 422 |
| GET | `/v1/tenant/settings` | Read alert threshold | 200 | 401 |
| PATCH | `/v1/tenant/settings` | Update alert threshold (0 < t ≤ 1) | 200 | 401, 422 |

## Transaction input

```json
{
  "external_id": "tx-000123",
  "customer_id": "cust-42",
  "amount": 1520.90,
  "currency": "BRL",
  "merchant_category": "electronics",
  "channel": "ecommerce",
  "country": "BR",
  "timestamp": "2026-11-30T03:12:00-03:00"
}
```

Send the timestamp with the local offset of the transaction: time-of-day signals use the local hour (feature 004, FR-401).

## Score response

```json
{
  "transaction_id": 17,
  "external_id": "tx-000123",
  "risk_score": 0.91,
  "risk_level": "high",
  "reasons": [
    "Amount is 8.4x this customer's average",
    "6 transactions in the last 24 hours",
    "Transaction at night (03:12)"
  ],
  "alert_id": 5,
  "model_version": "lgbm-2026.11.30-s42"
}
```

## Decision input

```json
{ "decision": "confirmed_fraud", "note": "Customer confirmed card was stolen" }
```
