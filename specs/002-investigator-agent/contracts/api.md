# API Contract: Investigator (v1 additions)

| Method | Path | Purpose | Success | Errors |
|--------|------|---------|---------|--------|
| POST | `/v1/alerts/{id}/investigate` | Run (or refresh) the investigation | 200 | 401, 404 |
| GET | `/v1/alerts/{id}/investigation` | Latest stored investigation | 200 | 401, 404 |
| GET | `/v1/policies/search?q=&limit=` | Ranked policy sections | 200 | 401, 422 |
| GET | `/v1/policies` | Default pack + tenant documents | 200 | 401 |
| POST | `/v1/policies` | Upload a Markdown document | 201 | 401, 422 |
| DELETE | `/v1/policies/{id}` | Delete a tenant document | 204 | 401, 404 |

## Investigation response

```json
{
  "alert_id": 1,
  "typologies": ["card_testing", "night_ecommerce"],
  "recommended_action": "block_card",
  "priority": "P1",
  "evidence": [
    "6 transactions in the previous 24 hours for this customer",
    "Transaction at 03:10, card-not-present"
  ],
  "citations": [
    {"section_id": "CARD-3.1", "title": "Card testing", "excerpt": "...", "score": 7.42}
  ],
  "narrative": "The pattern matches card testing [CARD-3.1] ...",
  "narrator": "template",
  "created_at": "2026-11-30T15:00:00"
}
```

## Policy upload

```json
{ "title": "Acme travel exceptions", "content": "## Travel notices\nCustomers who ..." }
```
