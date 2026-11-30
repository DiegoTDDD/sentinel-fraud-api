# Feature Specification: Fraud Scoring Core

**Feature Branch**: `001-fraud-scoring-core`
**Created**: 2026-11-30
**Status**: Implemented and deployed
**Input**: User description: "Multi-tenant fraud scoring core for Sentinel: ingest transactions, score them for fraud risk with an explainable model, create alerts above a tenant threshold, and let analysts review and decide alerts through an API."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Score a transaction in real time (Priority: P1)

A client company (tenant) sends a card transaction to Sentinel and immediately receives a risk score between 0 and 1, a risk level, and the main reasons behind the score.

**Why this priority**: Scoring is the core value of the product; every other capability builds on it.

**Independent Test**: Send one transaction to the scoring endpoint with a valid tenant key and receive a score, level and reasons.

**Acceptance Scenarios**:

1. **Given** a valid tenant API key, **When** the tenant submits a well-formed transaction, **Then** the response contains `risk_score` in [0, 1], `risk_level` (low/medium/high) and at least one reason.
2. **Given** an invalid or missing API key, **When** any transaction is submitted, **Then** the request is rejected with 401 and nothing is stored.
3. **Given** a malformed transaction (missing amount, negative amount, unknown currency), **When** it is submitted, **Then** the request is rejected with 422 and a field-level error.

---

### User Story 2 - Alerts are created for risky transactions (Priority: P2)

When a transaction's score is at or above the tenant's alert threshold, Sentinel opens an alert so an analyst can review it.

**Why this priority**: Turns scores into work items; without alerts the score is not actionable.

**Independent Test**: Set a tenant threshold, submit one transaction above and one below it, and list alerts: only the first appears.

**Acceptance Scenarios**:

1. **Given** a tenant threshold of 0.7, **When** a transaction scores 0.85, **Then** an alert with status `open` is created and linked to the transaction.
2. **Given** the same threshold, **When** a transaction scores 0.2, **Then** no alert is created.
3. **Given** a tenant updates its threshold, **When** new transactions arrive, **Then** the new threshold applies only to transactions scored after the update.

---

### User Story 3 - Analysts review and decide alerts (Priority: P3)

An analyst lists open alerts (highest risk first), opens one to see the transaction and reasons, and records a decision: confirmed fraud or legitimate.

**Why this priority**: Closes the loop and produces labelled outcomes for future model improvement.

**Independent Test**: Create alerts, list them, decide one, and verify its status and that it leaves the open queue.

**Acceptance Scenarios**:

1. **Given** several open alerts, **When** the analyst lists alerts, **Then** they are ordered by risk score descending and paginated.
2. **Given** an open alert, **When** the analyst decides `confirmed_fraud` with a note, **Then** the alert status, decision, note and timestamp are stored.
3. **Given** an alert that is already decided, **When** a second decision is submitted, **Then** it is rejected with 409.

---

### User Story 4 - Tenant isolation (Priority: P1, cross-cutting)

Tenants never see each other's transactions or alerts.

**Independent Test**: Two tenants submit transactions; each one's listings and lookups return only its own data; fetching another tenant's alert by id returns 404.

### Edge Cases

- Duplicate submission of the same `external_id` for a tenant returns the original result instead of scoring twice (idempotency).
- Very large amounts and amounts in uncommon currencies are still scored; unsupported currencies are rejected.
- Transactions for a customer with no history are scored using population-level behaviour.
- Model artifact missing at startup: the service refuses to start with a clear error instead of returning fake scores.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST authenticate every request with a per-tenant API key sent in the `X-API-Key` header.
- **FR-002**: System MUST validate transactions: positive amount, ISO 4217 currency from the supported list, merchant category, channel, timestamp, customer id and tenant-unique external id.
- **FR-003**: System MUST return a risk score in [0, 1], a risk level and the top 3 reasons for each scored transaction.
- **FR-004**: System MUST compute behavioural features per customer within the tenant (e.g. transaction count and amount in the last 24 hours, ratio to customer's average amount, new merchant category, night-time transaction).
- **FR-005**: System MUST create an alert when the score is at or above the tenant's threshold (default 0.7).
- **FR-006**: Tenants MUST be able to read and update their alert threshold.
- **FR-007**: Analysts MUST be able to list, fetch and decide alerts; decisions are `confirmed_fraud` or `legitimate` with an optional note.
- **FR-008**: System MUST scope all data access to the authenticated tenant.
- **FR-009**: System MUST be idempotent on `(tenant, external_id)`.
- **FR-010**: System MUST provide a seeded synthetic data generator that produces realistic transactions with labelled fraud patterns.
- **FR-011**: System MUST train the model from generated data with a fixed seed and store the model with version and evaluation metrics.
- **FR-012**: System MUST expose a health endpoint and the active model version.
- **FR-013**: System MUST provide a bulk scoring endpoint accepting up to 500 transactions per request.
- **FR-014**: When `SENTINEL_DEMO_API_KEY` is set, System MUST ensure a demo tenant with that key exists at startup, without creating duplicates on restart.
- **FR-015**: System MUST listen on the port given by the hosting platform (`PORT`) and redirect `/` to the interactive API docs (superseded by FR-301 in feature 003: `/` now opens the dashboard).

### Key Entities

- **Tenant**: A client company. Name, API key hash, alert threshold.
- **Transaction**: A payment event belonging to a tenant and customer. Amount, currency, merchant category, channel, country, timestamp, external id, score, level, reasons, model version.
- **Alert**: Review item for a risky transaction. Status (open/decided), decision, note, created and decided timestamps.
- **Model artifact**: Trained model plus version, feature list and evaluation metrics.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a held-out synthetic test set, the model reaches PR-AUC of at least 0.60 and ROC-AUC of at least 0.90 (fraud rate around 2%).
- **SC-002**: Single-transaction scoring responds in under 150 ms at p95 on a laptop.
- **SC-003**: 100% of isolation tests pass: zero cross-tenant reads.
- **SC-004**: A new developer can run the API and score a transaction in under 5 minutes using the README.

## Clarifications

### Session 2026-11-30

- Q: Which transaction types are in scope? → A: Card-not-present and card-present card payments only; transfers and PIX come later.
- Q: How do analysts authenticate? → A: In this feature, through the tenant API key; individual analyst accounts arrive with the dashboard feature.
- Q: Which currencies? → A: BRL, USD, EUR, GBP, ARS, MXN.
- Q: Where do explanations come from? → A: Per-transaction feature contributions from the model combined with human-readable rule hits; LLM explanations come in feature 002.
- Q: Real data? → A: No. Synthetic data only; no personal data is processed.
- Q: How will reviewers try it without installing anything? → A: A public demo on a free hosting tier (Render) with a published demo API key. Storage there is ephemeral SQLite: the demo resets on redeploy or idle restart, which is acceptable because all data is synthetic.

## Assumptions

- Fraud labels for training come from the synthetic generator.
- One region, one deployment; scale target is portfolio-level (thousands of transactions per minute), not bank-level.
- RAG over policies, the investigator agent and the web dashboard are separate features (002, 003).
