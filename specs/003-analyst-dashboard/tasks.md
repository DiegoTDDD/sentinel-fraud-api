# Tasks: Analyst Dashboard

## Phase 1: Backend (test-first)

- [x] T301 Write `tests/test_dashboard.py` (stats, seed limits and isolation, demo-info, static files, CSP, root redirect)
- [x] T302 Implement `/v1/stats`, `/v1/demo/seed`, `/demo-info`, `/app` mount and CSP until T301 passes

## Phase 2: Dashboard (US1–US4)

- [x] T303 Sign-in screen (key, demo key, error on rejected key)
- [x] T304 Queue with risk ruler, status filter, empty state with sample activity
- [x] T305 Case view: transaction, reasons, investigate, dossier with expandable citations, decision
- [x] T306 Overview: counts and score histogram with threshold
- [x] T307 Accessibility and mobile pass (keyboard, focus, reduced motion, 375 px): top bar wrapped at 375 px, fixed with nowrap and tighter spacing

## Phase 3: Verify and ship

- [x] T308 Browser check on local Docker: wrong key rejected, demo key, seed (1,106 transactions, 25 alerts), investigate with local LLM, citation opens policy, decision moves alert to Decided, overview histogram. Found: 'High amount' reason on a US$2.55 card check (fixed with regression test) and 'a electronics' grammar in evidence (fixed)
- [x] T309 README (EN + PT)
- [x] T310 Deploy and verify SC-301 on the public demo: public URL to a decided alert in 1 min 40 s (pass), but seeding 849 transactions took about 60 s on the free tier while the message said 'a few seconds'. Default sample reduced to 25 customers x 10 days and the message now states it can take up to a minute.
