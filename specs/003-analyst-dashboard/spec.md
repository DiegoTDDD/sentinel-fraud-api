# Feature Specification: Analyst Dashboard

**Feature Branch**: `003-analyst-dashboard`
**Created**: 2026-11-30
**Status**: Clarified
**Input**: User description: "A web dashboard where a fraud analyst works the alert queue: sees alerts by risk, opens a case, runs the investigator, reads the dossier with its policy citations and records a decision. Reviewers must be able to try it on the public demo without installing anything."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Work the queue (Priority: P1)

The analyst signs in with the tenant API key (or the demo key on the public demo), sees open alerts ordered by risk with a risk ruler showing score against the threshold, and opens one.

**Independent Test**: With alerts present, the queue lists them highest risk first; opening one shows the transaction, amount, merchant, country, time and model reasons.

### User Story 2 - Investigate and decide (Priority: P1)

From the case view, the analyst runs the investigator, reads the dossier (typologies, evidence, action, priority, narrative) with each citation expandable to its policy excerpt, and records "Confirmed fraud" or "Legitimate" with a note. The alert leaves the open queue.

### User Story 3 - See the overview (Priority: P2)

The analyst sees how many transactions were scored, open and decided alerts, the share confirmed as fraud, and the score distribution with the threshold marked.

### User Story 4 - Fill an empty demo (Priority: P1 for the public demo)

On an empty tenant, the analyst loads sample activity: a few weeks of synthetic transactions for a few dozen customers, scored by the real model, so the queue has realistic alerts.

### Edge Cases

- Wrong API key: the sign-in screen says the key was not accepted.
- Empty queue: the screen invites loading sample activity.
- Seeding a tenant that already has a lot of data is refused with a clear message.
- Policy or narrative text containing HTML is shown as text, never rendered.

## Requirements *(mandatory)*

- **FR-301**: System MUST serve the dashboard at `/app/` from the API itself (same origin, no separate deploy), and `/` MUST redirect there.
- **FR-302**: System MUST expose `GET /v1/stats` (tenant-scoped): transaction count, alerts by status, decisions by outcome, mean score, threshold, and a 10-bin score histogram.
- **FR-303**: System MUST expose `POST /v1/demo/seed` (tenant-scoped) that generates and scores synthetic activity ending now; at most 80 customers and 21 days per call; refused with 409 when the tenant already has 5,000 or more transactions.
- **FR-304**: System MUST expose `GET /demo-info` returning the demo key when the demo tenant is configured, else 404.
- **FR-305**: The dashboard MUST render all server text with text nodes (no HTML injection) and the app pages MUST send a restrictive Content-Security-Policy.
- **FR-306**: The dashboard MUST work with keyboard only, show visible focus, respect reduced motion and work on a phone-width screen.

## Success Criteria *(mandatory)*

- **SC-301**: A reviewer goes from the public URL to a decided alert in under 2 minutes without reading docs.
- **SC-302**: Seeding produces at least one alert with the default threshold and real model.
- **SC-303**: No third-party script runs on the dashboard (fonts only).

## Clarifications

### Session 2026-11-30

- Q: Framework? → A: No build step: one HTML file, one stylesheet, one ES module, served by FastAPI. Keeps the single free deploy, the CI unchanged and the attack surface small. A framework adds nothing a four-screen tool needs.
- Q: Where is the API key kept in the browser? → A: sessionStorage (cleared when the tab closes), wrapped in try/catch; never in the URL.
- Q: Analyst accounts? → A: Still the tenant key, as in 001; named analyst accounts are out of scope.
