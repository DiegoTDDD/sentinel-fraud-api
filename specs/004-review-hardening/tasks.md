# Tasks: Review Hardening

- [x] T401 Write failing tests for F1 to F8 (`tests/test_hardening.py`)
- [x] T402 F1/F2 fix: local-hour feature, night typology from features (FR-401, FR-402)
- [x] T403 F2/F4 fix: demo tenant read-only settings and policies; seed restricted and rate-limited (FR-403 to FR-405)
- [x] T404 F3 fix: 90-day escalation to P1; align policy text (FR-406)
- [x] T405 F5 fix: dashboard error states (FR-407)
- [x] T406 F6/F7 fix: database health check; prompt attribute escaping (FR-408, FR-409)
- [x] T407 F8: CLI tests (FR-410)
- [x] T408 README: known limitations section, honest scope
- [x] T409 Re-verify locally (Docker) and on the public demo: health 503 with Postgres stopped and ok after restart; dashboard error message with the API stopped; on the public demo the threshold change and policy upload return 403 (threshold stays 0.70), a second seed returns 429, 22:00-03:00 is stored as 01:00 UTC without a night reason and 02:30-03:00 carries the night reason.
