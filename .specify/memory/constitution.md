# Sentinel Constitution

Sentinel is a multi-tenant SaaS platform for fraud detection and compliance review in financial transactions. It scores transactions for risk, explains every alert, and gives analysts a queue to decide on them.

## Core Principles

### I. Product, Not Notebook
Every feature ships as a working capability behind a documented API: no logic lives only in notebooks. A feature is done when it can be called, tested and demonstrated end to end.

### II. Test-First for Decision Logic (NON-NEGOTIABLE)
Anything that decides an outcome (risk scores, thresholds, rule hits, tenant isolation, alert creation) is written test-first. Tests must fail before the implementation exists and pass after. Model quality is tested too: a model that falls below its agreed evaluation floor fails the build.

### III. Tenant Isolation by Default
Every read and write is scoped to the calling tenant. No endpoint may return, count or infer data from another tenant. Isolation has its own automated tests.

### IV. Explainable Decisions
Every alert carries the reasons that produced it (top contributing features and rule hits) in plain language. A score without an explanation is not shippable.

### V. Reproducible Data and Models
Synthetic data is generated from a seeded, versioned generator. Model training is deterministic for a given seed, and each trained model records its version, training data parameters and evaluation metrics.

### VI. Grounded, Optional AI
Language models explain; they never decide. Recommendations come from deterministic, tested policy logic. Generated text may cite only policy sections that were actually retrieved for that case; anything else is removed before it is stored. Every AI feature works without a model (deterministic fallback), so the product never depends on a paid or unavailable LLM.

## Engineering Standards

- Python 3.11+, typed code, `ruff` for lint, `pytest` for tests.
- Configuration through environment variables; no secrets in the repository.
- Public API described by OpenAPI; breaking changes bump the API version.
- Runs locally with one command and in containers for deployment.
- Low operating cost: free tiers and open-source components first.

## Workflow

- Every feature follows Spec Kit: constitution, specify, clarify, plan, tasks, implement.
- CI runs lint and the full test suite on every push.
- Documentation (README, architecture diagram) is updated in the same change as the behaviour it describes.

## Governance

This constitution overrides other practices in the repository. Amendments are recorded here with a version bump and a dated note explaining the change.

**Version**: 1.1.0 | **Ratified**: 2026-11-30 | **Last Amended**: 2026-11-30

- 1.1.0 (2026-11-30): added Principle VI for feature 002 (policy retrieval and investigator).
