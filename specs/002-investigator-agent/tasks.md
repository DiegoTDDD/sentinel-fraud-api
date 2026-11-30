# Tasks: Policy Retrieval and Alert Investigator

**Input**: `/specs/002-investigator-agent/` (spec, plan, contracts)
**Tests**: required (Constitution II); test tasks precede implementation.

## Phase 1: Setup

- [x] T201 Promote `httpx` to a runtime dependency; add LLM settings to `config.py`
- [x] T202 Write the default policy pack `src/sentinel/policies/default_pack.md` and include it as package data

## Phase 2: Foundational

- [x] T203 Write `tests/test_retrieval.py` (tokenizer, section splitting and ids, BM25 ranking, retrieval evaluation set for SC-201)
- [x] T204 Implement `src/sentinel/retrieval.py` until T203 passes
- [x] T205 Add `PolicyDocument`, `PolicySection`, `Investigation` models and schemas

## Phase 3: User Story 1 - Investigate (P1) 🎯

- [x] T206 [US1] Write `tests/test_investigator.py` (typology rules, action and priority mapping, escalation, investigation evaluation set for SC-202, template narrative)
- [x] T207 [US1] Implement `src/sentinel/investigator.py` until T206 passes
- [x] T208 [US1] Write `tests/test_investigation_api.py` (investigate, get, refresh, 404, isolation)
- [x] T209 [US1] Implement the investigation routes until T208 passes

## Phase 4: User Stories 2 and 3 - Policies (P2)

- [x] T210 [US2/US3] Extend `tests/test_investigation_api.py` (search, upload, list, delete, tenant-only visibility, uploaded section cited)
- [x] T211 [US2/US3] Implement policy routes until T210 passes

## Phase 5: User Story 4 - LLM narrator and guardrails (P1)

- [x] T212 [US4] Write `tests/test_guardrails.py` (invented citation removed, LLM error falls back, empty output falls back, injected policy text cannot change the action)
- [x] T213 [US4] Implement `src/sentinel/llm.py` and the LLM narrator until T212 passes
- [x] T214 [US4] Live check against local Ollama (`llama3.2:3b`) via Docker on Windows: first run hit the 60 s timeout on a cold model and fell back to the template (guardrail worked; default timeout raised to 120 s). Warm run: 10 s, narrator `llm:llama3.2:3b`, all citations grounded, but one sentence suggested "hold and verify" on a block case. Added the action-consistency guardrail (FR-209) and a regression test.

## Phase 6: Polish

- [x] T215 README (EN + PT): investigator section, architecture update, LLM configuration
- [x] T216 Latency check for SC-204 (template path): p50 4.8 ms, p95 8.2 ms over 100 calls
- [x] T217 Deploy and verify on the public demo: investigate 241 ms (template narrator), account takeover -> block_card P2 with CARD-3.2 cited; policy search top 3 correct. Note: Render auto-deploy is not wired (service created from a public repo URL), so this deploy was triggered manually.

## Dependencies

Setup → Foundational → US1 → US2/US3 → US4 → Polish.
