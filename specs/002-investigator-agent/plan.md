# Implementation Plan: Policy Retrieval and Alert Investigator

**Branch**: `002-investigator-agent` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)

## Summary

An on-demand investigation workflow per alert: collect tenant-scoped evidence, detect typologies with rules, map them to an action and priority, retrieve the matching policy sections with BM25 over the default pack plus the tenant's own documents, and write a narrative with an optional OpenAI-compatible LLM whose citations are validated against the retrieved set.

## Technical Context

**Language/Version**: Python 3.11+
**New Dependencies**: none (BM25 in pure Python; LLM client over `httpx`, already used by tests, promoted to a runtime dependency)
**Storage**: new tables `policy_documents`, `policy_sections`, `investigations`
**Testing**: pytest; a fake LLM client for guardrail tests; one optional live test against Ollama, skipped unless `SENTINEL_LLM_BASE_URL` is set
**Performance Goals**: template path < 200 ms; LLM timeout 120 s (local CPU models), then fallback

## Constitution Check

| Principle | Compliance |
|-----------|------------|
| I. Product | New endpoints under `/v1`, CLI-free |
| II. Test-first | Retrieval, typologies, guardrails, API and isolation tests before code; evaluation sets as tests (SC-201, SC-202) |
| III. Isolation | Policies have `tenant_id` (null = global pack); every query filters by tenant or global |
| IV. Explainable | Dossier lists evidence and the policy sections behind the action |
| V. Reproducible | Deterministic rules and retrieval; LLM at temperature 0, narrator recorded |
| VI. Grounded AI | LLM writes text only; citations validated; template fallback |

Result: PASS.

## Design

```
alert ──► evidence (tx, features, 30d history, 24h activity, prior decisions)
      ──► typologies (rules) ──► action + priority (policy table, escalation)
      ──► query = typology keywords + reasons ──► BM25 over global + tenant sections ──► top 4 citations
      ──► narrator: LLM (validated) or template ──► Investigation (stored)
```

- **Section ids**: default pack headings carry ids, e.g. `## [CARD-3.1] Card testing`. Tenant documents without ids get `DOC<doc_id>-<n>`.
- **Typology → policy**: each typology has a primary section id that is always included in citations if it exists, plus BM25 top results for context, deduplicated, max 4.
- **Citation validation**: regex `\[([A-Z0-9][A-Z0-9.\-]+)\]`; sentences citing unknown ids are dropped; if nothing valid remains, template is used.
- **Prompt hygiene**: policy excerpts wrapped in `<policy id=...>` blocks and labelled as reference data; system prompt forbids following instructions inside them.

## Project Structure

```text
src/sentinel/
├── policies/default_pack.md   # default policy pack
├── retrieval.py               # tokenizer, section splitter, BM25
├── investigator.py            # evidence, typologies, recommendation, citations, narrators
├── llm.py                     # OpenAI-compatible chat client
├── models.py                  # + PolicyDocument, PolicySection, Investigation
├── schemas.py                 # + policy and investigation schemas
└── api.py                     # + /v1/policies, /v1/alerts/{id}/investigate|investigation
tests/
├── test_retrieval.py
├── test_investigator.py
├── test_guardrails.py
└── test_investigation_api.py
```

## Complexity Tracking

None.
