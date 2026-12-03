# Sentinel

[![CI](https://github.com/DiegoTDDD/sentinel-fraud-api/actions/workflows/ci.yml/badge.svg)](https://github.com/DiegoTDDD/sentinel-fraud-api/actions/workflows/ci.yml)

**Multi-tenant fraud detection API that scores card transactions in milliseconds and explains every decision in plain language.**

[Português abaixo](#português)

## Live demo

**Analyst desk:** https://sentinel-fraud-api-3ixu.onrender.com (click *Use the demo key*, then *Load sample activity*)  
**API docs:** https://sentinel-fraud-api-3ixu.onrender.com/docs  
**Demo API key:** `demo-sentinel-2026`

Runs on Render's free tier: the first request after a quiet period can take about a minute while the service wakes up, and demo data resets on restart (all data is synthetic).

Sentinel is a SaaS backend for fraud teams. Client companies (tenants) send card transactions; Sentinel computes behavioural features from that customer's own history, scores the risk with a gradient-boosted model, explains the score with per-transaction SHAP contributions, and opens alerts for analysts above a threshold each tenant controls. Analysts review alerts and record decisions through the same API.

Features shipped: **001** fraud scoring core, **002** policy retrieval with an alert investigator, **003** the analyst desk, a web dashboard to work the queue, **004** fixes from a full review, and **005** analyst accounts with roles, an audit trail and database migrations, and **006** a redesigned app you can install on desktop and phone, with an Android package for Google Play.

## Highlights

| | |
|---|---|
| **Explainable** | Every score ships with its top 3 reasons, derived from LightGBM's native SHAP values (`pred_contrib`). |
| **Multi-tenant** | Every query is scoped to the API key's tenant; isolation has dedicated tests. |
| **No training/serving skew** | One feature function runs over the synthetic stream at training time and over stored history at serving time. |
| **Honest evaluation** | Time-based 80/20 split, plus a deliberately hard "stealth" fraud pattern so metrics are not inflated. |
| **Reproducible** | Seeded data generator; model version hashes training parameters and a data fingerprint. |
| **Fast** | p95 of 8.7 ms per scoring request on a laptop (target: 150 ms). |
| **Investigator** | One call turns an alert into a dossier: matched fraud typologies, evidence, recommended action, priority and the policy sections behind them (BM25 retrieval over a default pack plus each tenant's own policies). |
| **Grounded AI** | An optional LLM (local Ollama or any OpenAI-compatible API) writes the summary; it never picks the action, and sentences citing unretrieved sections or contradicting the action are removed. Without a model, a template writes it. |
| **Sign-in for people** | Analysts sign in with email and password (scrypt), get sessions that expire after 60 idle minutes or 12 hours, and are locked out for 15 minutes after five failed attempts. Admins invite people with one-time links; integrations keep API keys. |
| **Analyst desk** | A web dashboard served by the API itself: alert queue with a risk ruler per alert, case file, one-click investigation with clickable policy citations, decisions, and an overview of the score distribution. No build step, no third-party scripts, strict Content-Security-Policy. |
| **Tested** | 185 tests, written before the code (Spec Kit + TDD), including a model-quality floor, retrieval and investigation evaluation sets, and LLM guardrails. |

## Architecture

```mermaid
flowchart LR
    Client[Tenant system] -->|X-API-Key| API[FastAPI /v1]
    API --> Auth[Tenant auth<br/>SHA-256 key hash]
    Auth --> Svc[Scoring service]
    Svc -->|customer history, same tenant| DB[(PostgreSQL / SQLite)]
    Svc --> Feat[Feature builder]
    Feat --> Model[LightGBM + SHAP]
    Model --> Svc
    Svc -->|score >= threshold| Alert[Alert queue]
    Analyst[Analyst] -->|list / investigate / decide| API
    API --> Inv[Investigator]
    Inv -->|evidence, same tenant| DB
    Inv --> Rules[Typology rules<br/>action + priority]
    Inv --> BM25[BM25 over policy sections<br/>default pack + tenant docs]
    Inv -.optional.-> LLM[LLM narrator<br/>Ollama / OpenAI-compatible]
    LLM -.-> Guard[Guardrails<br/>citation + action checks]
```

## Model card

Reference model `lgbm-v1-s42-88fcf4cd`, trained on 2,000 synthetic customers over 45 days (125k transactions).

| Metric (time-based holdout, 25k transactions) | Value |
|---|---|
| ROC-AUC | 0.994 |
| PR-AUC | 0.904 |
| Recall at 1% false-positive rate | 0.896 |
| Fraud rate in holdout | 1.7% |

**Fraud patterns in the generator:** card testing (bursts of small online charges), account takeover (large purchases in unusual categories, often abroad), high-risk spree (gambling and digital goods within hours) and stealth fraud (ordinary-looking purchases, intentionally hard to detect). Legitimate look-alikes are included on purpose: travellers, big one-off purchases, night owls and gamers with bursts of small digital purchases.

**Limitations:** the data is synthetic, so these numbers show the pipeline works end to end, not how the model would perform on a real portfolio. Real deployments need calibration on labelled production data and drift monitoring.

**Features:** amount (log, BRL), ratio to the customer's 30-day average, 30-day history size, count and sum in the last 24 h, time since previous transaction, night-time flag, new merchant category, foreign country, e-commerce channel, merchant-category risk prior.

## Quickstart

```bash
pip install -e ".[dev]"
sentinel train                       # trains and saves artifacts/model.joblib + model_card.json
sentinel create-tenant "Acme Bank"   # prints an API key once
make run                             # http://localhost:8000/docs
```

Score a transaction:

```bash
curl -X POST localhost:8000/v1/transactions/score \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"external_id":"tx-1","customer_id":"c1","amount":420,"currency":"USD",
       "merchant_category":"jewelry","channel":"ecommerce","country":"NG",
       "timestamp":"2026-11-30T03:10:00-03:00"}'
```

```json
{
  "transaction_id": 2,
  "external_id": "tx-1",
  "risk_score": 0.990136,
  "risk_level": "high",
  "reasons": [
    "Card-not-present (e-commerce) transaction",
    "Country differs from the customer's usual country",
    "Transaction at night (00:00 to 06:00)"
  ],
  "alert_id": 1,
  "model_version": "lgbm-v1-s42-88fcf4cd"
}
```

With Docker and PostgreSQL:

```bash
docker compose up --build
```

## Timestamps

Send each transaction's timestamp with the offset of the place where it happened, for example `2026-11-30T22:00:00-03:00` for 22:00 in Brasília. Sentinel stores it in UTC but computes time-of-day signals (night-time activity) from the local hour, which is how the model was trained. A timestamp in UTC (`Z`) is taken as is, so a 22:00 purchase in Brasília sent as `01:00Z` would be read as night-time.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness and active model version |
| POST | `/v1/transactions/score` | Score one transaction (idempotent on `external_id`) |
| POST | `/v1/transactions/score/bulk` | Score up to 500 transactions |
| GET | `/v1/transactions/{id}` | Fetch a scored transaction |
| GET | `/v1/alerts` | List alerts, highest risk first (`status`, `limit`, `offset`) |
| GET | `/v1/alerts/{id}` | Alert with its transaction and reasons |
| POST | `/v1/alerts/{id}/decision` | `confirmed_fraud` or `legitimate`, with a note |
| POST | `/v1/alerts/{id}/investigate` | Build (or refresh) the investigation dossier |
| GET | `/v1/alerts/{id}/investigation` | Latest dossier for an alert |
| GET | `/v1/policies/search?q=` | Ranked policy sections |
| GET / POST | `/v1/policies` | List policies; upload a Markdown policy (tenant-only) |
| DELETE | `/v1/policies/{id}` | Delete a tenant policy |
| GET / PATCH | `/v1/tenant/settings` | Read or change the alert threshold |
| GET | `/v1/stats` | Counts and score histogram for the overview |
| GET | `/v1/me` | Who is calling and with which role |
| GET / POST | `/v1/analysts` | List or create analyst accounts (admin) |
| DELETE | `/v1/analysts/{id}` | Deactivate an account (admin) |
| GET | `/v1/audit` | Audit trail, newest first (admin) |
| POST | `/v1/demo/seed` | Generate and score sample activity (max 80 customers, 21 days) |

Full contract: [`specs/001-fraud-scoring-core/contracts/api.md`](specs/001-fraud-scoring-core/contracts/api.md). Interactive docs at `/docs`.

## Install the app

| Where | How |
|---|---|
| Windows, macOS, Linux | Open the demo in Chrome, Edge or Opera and choose *Install app* (sidebar button or the address-bar icon). It opens in its own window. |
| Android | Open the demo in Chrome and choose *Install app*, or install the signed APK from the releases. A Play Store bundle (`.aab`) is built from [`android/`](android/README.md). |
| iPhone | Safari, *Share > Add to Home Screen*. |

The installed app caches only its shell (HTML, CSS, JavaScript, fonts, icons) through a service worker versioned by content, so a new release replaces the old cache; API responses are never cached. Fonts are self-hosted, so the page loads nothing from third parties and the Content-Security-Policy allows no outside origins.

## Analyst desk

Open the site, sign in with the tenant key (or *Use the demo key* on the public demo), and on an empty tenant press *Load sample activity*: ten days of synthetic transactions for 25 customers (a few hundred) are generated and scored by the real model, which fills the queue with realistic alerts.

- **Queue:** open or decided alerts, highest risk first. Each row has a risk ruler: the dot is the score on a 0 to 1 scale and the tick is the tenant's alert threshold.
- **Case file:** amount, merchant, channel, country and time; the model's reasons; *Investigate* runs the investigator and shows the action, priority, matched patterns, evidence and narrative, where each citation opens the policy it refers to.
- **Decision:** *Confirm fraud* or *Mark legitimate*, with an optional note.
- **Overview:** transactions scored, open and decided alerts, share confirmed as fraud, and the score histogram with the threshold.

Built as one HTML file, one stylesheet and one ES module, served at `/app/` by FastAPI: same origin, one deploy, no build step. Server text is only rendered through text nodes (a test fails the build if `innerHTML` appears), and the page sends a strict Content-Security-Policy with no inline scripts.

**Found while testing it in a browser:** a US$ 2.55 card check was explained by the model as "High amount", and the local LLM then repeated "a large amount" in its summary. The amount reason now distinguishes very small amounts (typical of card checks) from high ones, with a regression test.

## Accounts, roles and audit trail

The tenant key acts as admin. Admins create named analyst accounts, each with its own key, shown once:

```bash
curl -X POST localhost:8000/v1/analysts -H "X-API-Key: $TENANT_KEY" \
  -H "Content-Type: application/json" -d '{"name": "Ana", "role": "analyst"}'
```

| Action | analyst | admin |
|---|---|---|
| Read alerts, transactions, stats, policies | yes | yes |
| Investigate and decide alerts | yes | yes |
| Score transactions (system integration) | no | yes |
| Change settings, manage policies and accounts, load sample data | no | yes |
| Read the audit trail | no | yes |

### Signing in

People sign in with email and password; machines keep API keys.

1. An admin invites someone with an email (from the app's Overview, or the API). Sentinel returns a one-time setup link, valid 72 hours:
   ```bash
   curl -X POST localhost:8000/v1/analysts -H "X-API-Key: $TENANT_KEY" -H "Content-Type: application/json" \
     -d '{"name": "Marina", "email": "marina@bank.com", "role": "analyst"}'
   # -> "setup_token": "st_..."   open /app/#/setup/st_...
   ```
2. The person opens the link and chooses a password (12 to 128 characters, not on a common-password list, not containing their email). The token sits in the URL fragment, so it never reaches server logs, and the app removes it from the address bar.
3. `POST /v1/auth/login` returns a session; every route accepts `Authorization: Bearer <session>` with that person's role.

| Rule | Value |
|---|---|
| Password hashing | scrypt, N=2^14, r=8, p=1, per-password salt, parameters stored with the hash |
| Session | 256-bit random token, only its SHA-256 stored; ends after 60 idle minutes, 12 hours, sign-out, reset or deactivation |
| Guessing | 5 failures for an email in 15 minutes lock it for 15 minutes (429 with `Retry-After`), for unknown emails too; failure records hold a hash of the email, never the email |
| Enumeration | Wrong email, wrong password, inactive account and pending invite all get the same message; unknown emails still cost one hash |
| Reset | `POST /v1/analysts/{id}/reset-password`: old password and all sessions stop working, a new setup link is issued |

Sign-ins, failed sign-ins on real accounts, sign-outs, passwords set and resets go to the audit trail. Details in [specs/007-analyst-sign-in](specs/007-analyst-sign-in/spec.md).

Every decision, investigation, threshold change, policy change, account change and sample load is written to an append-only `audit_events` table in the same database transaction as the change, with who did it and what changed (no keys; notes cut to 200 characters). Decided alerts carry `decided_by`. Deactivating an account revokes its key immediately.

## Database migrations

The schema is versioned with Alembic (`src/sentinel/migrations`) and upgraded at startup. A database created by an earlier version (tables but no migration history) is recognised, stamped at the baseline and upgraded in place: verified on the local PostgreSQL volume from version 004, which kept its 344 transactions and 18 alerts. A test fails if the migrated schema differs from the models.

## Investigator

`POST /v1/alerts/{id}/investigate` collects the evidence for the alert (the transaction, the customer's last 24 hours and 30 days, previous confirmed frauds, all within the tenant), detects typologies with tested rules (card testing, account takeover, high-risk spree, cross-border new category, night e-commerce), maps them to an action (`block_card`, `hold_and_verify`, `manual_review`, `release`) and a priority, and retrieves the policy sections that apply.

Example from a live run with local Ollama (`llama3.2:3b`, 8 s):

```json
{
  "typologies": ["account_takeover"],
  "recommended_action": "block_card",
  "priority": "P2",
  "evidence": ["Risk score 0.897 against an alert threshold of 0.70",
               "Amount is 24.7x the customer's 30-day average",
               "Country NG differs from the customer's usual country BR",
               "First purchase in the jewelry category"],
  "citations": [{"section_id": "CARD-3.2", "title": "Account takeover and stolen card use"},
                {"section_id": "ESC-4.1", "title": "Priority and response times"}],
  "narrative": "... [CARD-3.2] indicates that account takeover occurs when a fraudster uses a customer's card ... Recommended action: block the card and contact the customer. Priority P2.",
  "narrator": "llm:llama3.2:3b"
}
```

**Guardrails (Constitution VI):** the action and priority come from deterministic code; the model only writes text. Sentences citing a section that was not retrieved, or suggesting another action, are dropped, and the official action line is always appended. Policy text is passed to the model as quoted data, so instructions hidden in an uploaded policy cannot change the decision. If the model errors, times out or returns ungrounded text, the template narrator is used and the fallback is recorded in `narrator`.

**Found while testing with a real model:** the first live run suggested "hold and verify" on a block case even though every citation was valid. That led to the action-consistency check and its regression test. Small local models can also cite a valid but less relevant section (e.g. the priority policy for the blocking step); the dossier's `citations` list remains the reference.

**Evaluation:** retrieval finds the expected section in the top 3 for 11 of 11 evaluation queries; the investigator picks the correct action for 6 of 6 scenarios (one per typology plus no-match). Investigation without a model: p50 4.8 ms, p95 8.2 ms.

**Use a model (optional):**

```bash
# local Ollama
SENTINEL_LLM_BASE_URL=http://localhost:11434/v1 SENTINEL_LLM_MODEL=llama3.2:3b make run
# docker compose (Ollama on the host)
SENTINEL_LLM_BASE_URL=http://host.docker.internal:11434/v1 docker compose up --build
```

The public demo runs without a model (template narrator).

## Review and known limitations

After the three features shipped, a full review (coverage run, code read-through, targeted probes, abuse tests against the public demo) found eight problems. All are fixed with regression tests in `tests/test_hardening.py`; details in [specs/004-review-hardening](specs/004-review-hardening/spec.md):

| Found | Fix |
|---|---|
| Night-time signal computed in UTC, but the model was trained on local time: a 22:00 purchase in Brasília was read as 01:00, night | Local hour taken from the client's offset; storage stays UTC |
| Any visitor could change the shared demo's threshold, publish policy text to everyone, and seed without limit | Demo settings and policies are read-only; sample data limited to one load per minute |
| Policy ESC-4.1 says a confirmed fraud in the last 90 days means P1; the code escalated one level, with no time window | 90-day window, P1, policy text aligned |
| Sample data could be loaded into any tenant, including real ones | Only the demo tenant, or with `SENTINEL_ALLOW_SAMPLE_DATA=true` locally |
| Dashboard stuck on "Opening the case file." if a request failed | Error messages on every view |
| `/health` said ok with the database down | Health runs `SELECT 1`, 503 when unreachable |
| Policy titles were placed unescaped inside the LLM prompt's markup | Escaped |
| The CLI had no tests | Tested |

**What this project is not (yet):** it is a portfolio-grade system, not a production deployment at a bank.

- **Synthetic data only.** The metrics show the pipeline works end to end; they say nothing about performance on a real portfolio, which would need labelled production data, calibration and drift monitoring.
- **No MFA or single sign-on yet.** People sign in with email and password (feature 007); there is no second factor, no SAML/OIDC, and API keys for integrations do not expire.
- **Setup links are handed over by the admin.** Sentinel does not send email; the admin copies the one-time link to the person.
- **Limited abuse protection.** Only sample loading is rate-limited, in memory, per process.
- **Keyword retrieval.** BM25 finds policies by shared words; it misses paraphrases that semantic search would catch.
- **Small local LLM.** `llama3.2:3b` sometimes cites a valid but less relevant section; the guardrails keep it grounded, not insightful.
- **Fixed currency rates** for amount normalisation.
- **Free hosting.** The demo sleeps after inactivity (first request can take about a minute) and its data resets on restart.
- **Deploys are manual.** The Render service builds from the public repository URL, so a push does not deploy by itself: deploy from the Render dashboard (*Manual Deploy > Deploy latest commit*) after CI passes.
- **CI runs on SQLite.** PostgreSQL runs through `docker-compose.test.yml` (186 passed on PostgreSQL 16 on 2026-12-03); the PostgreSQL job in `.github/workflows/ci.yml` is not active.

## How it was built

Spec-driven with [GitHub Spec Kit](https://github.com/github/spec-kit): [constitution](.specify/memory/constitution.md) → spec (with clarifications) → plan → tasks → implementation, for each feature: [001 scoring core](specs/001-fraud-scoring-core/spec.md), [002 investigator](specs/002-investigator-agent/spec.md), [003 analyst desk](specs/003-analyst-dashboard/spec.md), [004 review hardening](specs/004-review-hardening/spec.md) and [005 accounts, audit and migrations](specs/005-accounts-audit-migrations/spec.md). Since 005, every feature also goes through an adversarial checklist (attempts to break it) before it is called done, and the test suite runs on both SQLite and PostgreSQL. Tests were written before each module.

## Project layout

```
src/sentinel/
  api.py         FastAPI app and routes
  services.py    scoring workflow, alerts, decisions (tenant-scoped)
  features.py    behavioural features shared by training and serving
  ml.py          training, evaluation, SHAP explanations, persistence
  synthetic.py   seeded generator with labelled fraud patterns
  investigator.py  evidence, typologies, action/priority, citations, template narrator
  retrieval.py   policy section splitting and BM25 search
  llm.py         OpenAI-compatible client, LLM narrator and guardrails
  policies/      default policy pack (illustrative)
  web/           analyst desk: index.html, app.css, app.js
  migrate.py     Alembic runner used at startup
  migrations/    versioned schema (0001 baseline, 0002 accounts and audit)
  models.py      SQLAlchemy entities
  schemas.py     request/response contracts
  cli.py         generate | train | create-tenant
tests/           185 tests: features, data, model quality, API, alerts, isolation,
                 retrieval, investigator, guardrails, dashboard, review regressions,
                 accounts and audit, migrations (+2 PostgreSQL-only, +1 live LLM, opt-in)

Run the whole suite on PostgreSQL 16 with one command (no local Python needed):
  docker compose -f docker-compose.test.yml run --rm tests
```

---

## Português

**Demo online:** https://sentinel-fraud-api-3ixu.onrender.com (clique em *Use the demo key* e depois em *Load sample activity*). API: `/docs`, chave de demonstração `demo-sentinel-2026`. Roda no plano gratuito do Render: a primeira chamada depois de um tempo parado pode levar cerca de um minuto.

**API multi-tenant de detecção de fraude que pontua transações de cartão em milissegundos e explica cada decisão em linguagem simples.**

O Sentinel é o backend de um SaaS para times de prevenção a fraude. Empresas clientes enviam transações; o Sentinel calcula sinais de comportamento a partir do histórico daquele cliente, gera um score de risco com um modelo de gradient boosting, explica o score com valores SHAP por transação e abre alertas para analistas quando o score passa do limite que cada empresa define. Os analistas revisam e registram a decisão pela própria API.

**Investigador (entrega 002):** para cada alerta, monta um dossiê com os padrões de fraude encontrados, as evidências, a ação recomendada, a prioridade e as seções de política que se aplicam (busca BM25 no pacote padrão e nas políticas próprias de cada empresa). Um modelo de linguagem opcional (Ollama local ou API compatível com OpenAI) escreve o resumo, mas nunca decide a ação; frases que citam seções não recuperadas ou que contradizem a ação são removidas. Testado ao vivo com `llama3.2:3b`: o teste revelou uma frase que sugeria outra ação, o que levou à checagem de coerência.

**Destaques:** explicação das 3 principais razões de cada score; isolamento total entre empresas, com testes próprios; o mesmo código de features no treino e em produção; avaliação com divisão temporal e um padrão de fraude difícil de propósito, para não inflar as métricas; versão do modelo atrelada aos parâmetros e à impressão digital dos dados; p95 de 8,7 ms por requisição; 185 testes escritos antes do código.

**Métricas do modelo de referência** (holdout temporal com 25 mil transações): ROC-AUC 0,994, PR-AUC 0,904, recall de 89,6% com 1% de falso positivo. Os dados são sintéticos: os números mostram que o pipeline funciona de ponta a ponta, não o desempenho numa carteira real.

**Como rodar:** `pip install -e ".[dev]"`, depois `sentinel train`, `sentinel create-tenant "Acme Bank"` e `make run`. A documentação interativa fica em `http://localhost:8000/docs`.

**Painel do analista (entrega 003):** site servido pela própria API, com fila de alertas ordenada por risco (cada linha tem uma régua com o score e o limite da empresa), pasta do caso, investigação com um clique e citações clicáveis, registro de decisão e visão geral com a distribuição dos scores. Sem etapa de build, sem scripts de terceiros e com política de segurança de conteúdo restrita. O teste no navegador revelou que uma compra de US$ 2,55 era explicada como "valor alto"; a explicação foi corrigida e ganhou teste.

**Revisão e limitações:** uma revisão completa depois das três entregas encontrou oito problemas, todos corrigidos com testes: o sinal de "madrugada" era calculado em UTC (uma compra às 22h em Brasília virava 1h da manhã); qualquer visitante podia alterar o demo compartilhado; a regra de 90 dias da política não era aplicada; dados de exemplo podiam entrar em empresas reais; o painel travava em caso de erro; o `/health` não checava o banco; títulos de políticas iam sem escape para o prompt; e a linha de comando não tinha testes. O projeto é de nível portfólio, não de produção: usa só dados sintéticos e a busca de políticas é por palavras-chave.

**Login com e-mail e senha (entrega 007):** os analistas entram com e-mail e senha, não mais colando chave de API. O admin convida pelo app e recebe um link de uso único (vale 72 horas) para a pessoa criar a própria senha; o admin nunca vê a senha. Senhas com hash scrypt, sessão que termina após 60 minutos parado ou 12 horas, bloqueio de 15 minutos depois de cinco tentativas erradas (inclusive para e-mails que não existem, para não revelar quem tem conta), redefinição de senha que derruba todas as sessões, e tudo isso registrado na auditoria. Chaves de API continuam para integrações entre sistemas. Ainda não há segundo fator (MFA) nem login corporativo (SSO).

**App para PC e celular (entrega 006):** visual novo de console escuro para plantão de fraude, com um medidor de risco em cada caso, barra lateral no PC e abas embaixo no celular. Instala como app pelo navegador (Chrome, Edge ou Opera no Windows; Chrome no Android; Safari no iPhone) e há um pacote Android (`.aab`) pronto para a Play Store, gerado com Bubblewrap e assinado com uma chave guardada fora do repositório.

**Contas, auditoria e migrações (entrega 005):** contas de analista com papéis (analista ou admin), cada uma com chave própria; trilha de auditoria que registra quem decidiu, investigou ou mudou cada coisa, gravada na mesma transação da mudança e sem possibilidade de edição pela API; e migrações de banco com Alembic, testadas atualizando um banco Postgres real da versão anterior sem perder dados. Antes de ser considerada pronta, a entrega passou por uma lista de 24 tentativas de ataque (analista tentando agir como admin, chave desativada, acesso entre empresas, alteração da auditoria), todas barradas. Os testes rodam em SQLite e em PostgreSQL.
