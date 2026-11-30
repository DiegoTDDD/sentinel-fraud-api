# Implementation Plan: Analyst Dashboard

**Branch**: `003-analyst-dashboard` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)

## Summary

Static dashboard (`src/sentinel/web/`: `index.html`, `app.css`, `app.js`) mounted at `/app` by FastAPI, plus three backend additions: `/v1/stats`, `/v1/demo/seed` and `/demo-info`.

## Constitution Check

| Principle | Compliance |
|-----------|------------|
| I. Product | The dashboard drives only public `/v1` endpoints |
| II. Test-first | Stats, seed, demo-info, static serving and CSP tested before code; UI verified in a real browser |
| III. Isolation | Stats and seed scoped to the calling tenant |
| IV. Explainable | Case view shows model reasons and the dossier with expandable citations |
| V. Reproducible | Seed uses the seeded generator; the seed number is returned |
| VI. Grounded AI | Dossier shows which narrator wrote the text |

## Design

- Palette: steel `#EEF1F4`, surface `#FFFFFF`, ink `#1B2430`, cobalt `#2F4FA8` for actions, risk scale `#3F7D5B` → `#C98A1B` → `#B3261E`.
- Type: Public Sans (interface, tabular figures) and Source Serif 4 (dossier narrative only).
- Signature element: a risk ruler per alert (score on 0–1 with the tenant threshold tick).
- Layout: queue list on the left, case file on the right; stacked on narrow screens.

```
+----------------------------------------------------------------+
| Sentinel   Queue  Overview          Demo tenant   Sign out     |
+----------------------+-----------------------------------------+
| Open | Decided       |  R$ 2,226.00  jewelry, NG, 15:10        |
| [ruler] R$ 2,226 ... |  [risk ruler ........|.....o]            |
| [ruler] R$ 640 ...   |  Model reasons                          |
|                      |  [Investigate]  -> dossier + citations  |
|                      |  [Confirmed fraud] [Legitimate] note    |
+----------------------+-----------------------------------------+
```

## Project Structure

```text
src/sentinel/web/index.html, app.css, app.js
src/sentinel/api.py        + /app mount, CSP, /v1/stats, /v1/demo/seed, /demo-info
src/sentinel/services.py   + stats(), seed_demo()
tests/test_dashboard.py
```
