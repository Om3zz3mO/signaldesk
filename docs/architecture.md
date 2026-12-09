# Architecture

## Where things run
| Part | Runs on | Notes |
|---|---|---|
| Daily pipeline | GitHub Actions (`daily.yml`) | ingest, score, CRM sync, alerts, deal poll, in that order |
| Stale-run check | GitHub Actions (`stale.yml`) | alerts if no successful ingest in 36 hours |
| Database | Neon (Postgres) | all state lives here |
| API (`/health`, `/health/live`) | Render free tier | sleeps when idle; the daily job does not depend on it |
| CRM | Salesforce Developer Edition | External Client App, client-credentials flow |
| Alerts | Telegram bot | real rep only; fake reps are recorded but not messaged |
| ML experiments | Kaggle notebooks (offline) | nothing from them runs in production |
| Agent | run by hand from a terminal | brief, then review, then approve |

## Pipeline stages
Every stage is safe to run twice.

| Stage | What it writes | Why a rerun changes nothing |
|---|---|---|
| ingest | accounts, aliases, signals, `pipeline_runs` | signals have a unique key (source, post, type); accounts are matched, not duplicated |
| score | `scores` | a row is written only if the score, rules version or reasons changed |
| sync | CRM accounts, `accounts.crm_*` | upsert by external ID; a content hash skips unchanged accounts |
| alerts | `alerts_sent`, `outreach_events` | a unique (account, rep, day) row is written before the message; repeat only on a rise of 10 |
| poll | `outreach_events` | unique key per (opportunity, stage, change time); watermark plus a 5-minute overlap |
| agent | `outreach_events` (brief, approved, note_synced) | briefs keyed by a hash of the facts and prompt version; the approved note is written once |

## Failure handling
- Bad records go to `failed_records` and the run continues; the run's status is `partial`.
- Retries with exponential backoff and jitter on 429 and 5xx, honouring `Retry-After`.
- A failed run sends a Telegram message; a run that never starts is caught by the stale check.
- API limits: the Salesforce client reads its usage header and stops at 90% of the daily limit.

## Data model
```mermaid
erDiagram
    accounts ||--o{ account_aliases : "merged names"
    accounts ||--o{ contacts : "synthetic people"
    accounts ||--o{ signals : "evidence"
    accounts ||--o{ scores : "history"
    accounts ||--o{ outreach_events : "alerts, briefs, deal changes"
    accounts ||--o{ alerts_sent : "one per day"
    reps ||--o{ alerts_sent : "capacity"
    reps ||--o{ accounts : "assigned"
    pipeline_runs ||--o{ failed_records : "bad rows"

    accounts {
        int id PK
        string signaldesk_id UK
        string name
        string name_norm
        string domain
        string country
        int employee_count
        string crm_type
        string crm_id
        string crm_hash
        int assigned_rep_id FK
        datetime first_seen
        datetime last_seen
    }
    account_aliases {
        int id PK
        int account_id FK
        string alias
        string source
    }
    contacts {
        int id PK
        int account_id FK
        string name
        string email
        boolean is_synthetic
    }
    signals {
        int id PK
        int account_id FK
        string type
        int strength
        string evidence_text
        string evidence_url
        datetime detected_at
        string dedupe_key UK
    }
    scores {
        int id PK
        int account_id FK
        int score
        string rules_version
        json reasons
        datetime computed_at
    }
    reps {
        int id PK
        string name
        string telegram_chat_id
        array countries
        int capacity
        date ooo_until
    }
    outreach_events {
        int id PK
        int account_id FK
        string type
        json payload
        string dedupe_key UK
        datetime created_at
    }
    alerts_sent {
        int id PK
        int account_id FK
        int rep_id FK
        date alert_date
    }
    pipeline_runs {
        int id PK
        string pipeline
        string status
        int rows_in
        int rows_out
        string git_sha
        datetime started_at
        datetime finished_at
    }
    failed_records {
        int id PK
        int pipeline_run_id FK
        string source
        json payload
        string error
    }
```

`alerts_sent` is unique on (account, rep, day). `contacts` is empty in practice: every contact
would be synthetic (a database constraint enforces `is_synthetic`).

## Design choices worth knowing
- **Rules stay the production detector.** The ML experiments ranked posts better but could not be
  turned into a good cut-off; see `ml-experiments.md`.
- **The agent never writes facts.** The evidence block is printed by code from the database; the model
  writes one short paragraph, and code adds the subject, offer sentence, closing question and sign-off.
- **CRM-agnostic interface.** `CRMClient` has a Salesforce adapter and an in-memory fake used by tests
  and the scale test; adding HubSpot would be one new file.
- **Polling, not webhooks.** Salesforce has no built-in signed webhook, and the API host sleeps.
