# Tasks: Analyst Sign-in (007)

- [x] T701 Tests first: password hashing and policy (tests/test_auth.py)
- [x] T702 Tests first: invite, setup token single use and expiry, login, session use, logout, idle and absolute expiry, lockout for known and unknown emails, identical 401 messages, reset, deactivate revokes, both credentials → 400, tenant isolation, demo cannot invite, audit without secrets
- [x] T703 Models, migration 0003 and migration test from 0002 with data
- [x] T704 security.py and auth.py services; API routes; make T701–T703 pass
- [x] T705 Web app: sign-in, setup screen, team management. Browser check on the local Docker build (database migrated 0002 → 0003 with existing data): invite from the Team panel, setup link opened, common password refused with its message, good password signs in and the token leaves the address bar, sign-out, wrong password message, sign-in with mixed-case email, reused link refused (400), Team panel and audit labels at 375 px with no horizontal scroll.
- [ ] T706 README (EN+PT) and known limitations (no MFA/SSO yet); CI green; deploy and verify on the public demo

## Found along the way

- Repeated full-suite runs showed one intermittent failure (about 1 run in 6), unrelated to sign-in: the synthetic generator crashed with `KeyError: 'timestamp'` when a small sample (2 customers, 1 day) produced no transactions, about 5% of seeds. A visitor loading a tiny sample would have seen a 500. Fixed with an explicit column list and a regression test (`test_a_quiet_sample_with_no_transactions_is_an_empty_frame_not_a_crash`); generated data for every non-empty seed is byte-identical, so the deployed model is unchanged.
