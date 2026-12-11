# SignalDesk

[![CI](https://github.com/Om3zz3mO/signaldesk/actions/workflows/ci.yml/badge.svg)](https://github.com/Om3zz3mO/signaldesk/actions/workflows/ci.yml)

A backend for a go-to-market team: it finds companies that look like they are working on
security compliance (ISO 27001, TISAX, SOC 2, NIS2), scores them with reasons a rep can read,
puts them into a CRM, tells the right rep who to call and why, and drafts a research note and
email for a human to approve. Built as a portfolio project around the daily work of a GTM engineer.

**All data is public or synthetic.** Contacts are fake, the CRM is a Salesforce Developer Edition
org, and the job posts come from public job boards. See `docs/data-and-compliance.md`.

## What it does

```mermaid
flowchart LR
    A["Arbeitnow job posts"] --> B["Ingest: retries, rate limits"]
    B --> C["Signals: English and German keywords"]
    C --> D["Dedupe: domain, name, aliases, fuzzy"]
    D --> E[("Postgres on Neon")]
    E --> F["Score 0-100 with reasons"]
    F --> G["Sync to Salesforce by external ID"]
    F --> H["Route to a rep, send Telegram alert"]
    G --> I["Poll Opportunity stage changes"]
    I --> E
    F --> J["Agent: note and email draft"]
    J --> K{"Human approval"}
    K -->|approve| L["Task note in Salesforce, email never sent"]
    M["GitHub Actions daily run"] -.-> B
    M -.->|failure| N["Telegram failure alert"]
```

- **Ingest and signals.** Pulls job posts, finds standards and security roles in English and German.
- **Dedupe.** Merges repeat companies by domain, normalised name, alias and a fuzzy match, and
  records every merge. Running the pipeline twice changes nothing.
- **Score.** A 0 to 100 score where every point has a stated reason. Companies that sell
  compliance work (vendors, consultancies) score 0.
- **CRM sync.** Upserts accounts into Salesforce by an external ID, in batches, with retries and
  API-limit awareness. A second run sends nothing.
- **Routing and alerts.** Matches accounts to reps by country and capacity and sends a Telegram
  message. An account is alerted again only when its score rises by 10 or more.
- **Deal changes.** Polls Salesforce for Opportunity stage changes and records them.
- **Agent.** Writes a short note and an email draft from the stored evidence only, checks them
  mechanically, and waits for a person to approve. Nothing is ever sent.
- **Reliability.** Daily run with structured logs, Telegram alerts on failure, a stale-run check,
  a `/health` endpoint, and a runbook.

## What I measured

| Question | Result |
|---|---|
| Do the keyword rules find compliance buyers? (400 hand-labelled posts) | Precision 83% (69-91%) and recall 53% (37-69%) for strong+maybe. For strong only: precision 32%, recall 100% with a wide interval (48-100%) because there are only 13 strong posts. |
| Can an LLM or embeddings do better? | Ranking quality for strong+maybe: rules 0.76 AUC, Qwen 7B 0.89, embeddings plus logistic regression 0.92. Turning a ranking into a good cut-off failed, so **none of it is in the pipeline**. See `docs/ml-experiments.md`. |
| Does it hold at 10x volume? | At 100,000 posts: scoring 9.3 min to 8.4 s, first CRM sync 104 s to 15 s, alerts 57 s to 20 s. See `docs/scaling.md`. |
| Are the agent's texts grounded? | v2: 6 of 16 emails had an unsupported statement and the checker caught none of the 7 errors. v3 (email assembled by code): 0 of 11 notes and 2 of 11 emails on fresh cases. See `docs/agent-eval.md` and `docs/agent-v3-result.md`. |

## Honest limits

- The gold set is **one Arbeitnow snapshot (1,397 posts), labelled by one person**: 13 strong, 29 maybe,
  349 none, 9 vendor. Intervals are wide and the labeller also wrote the prompts.
- There are **no real "bought compliance" outcomes**. Everything is measured against my own labels.
- A re-label of 30 posts showed the strong/maybe boundary is the unstable part (3 of 12 maybes became strong). Counting those three as strong would lower the strong-only recall above from 100% to about 80%, so lead with the strong+maybe numbers.
- The agent's checker looks at vocabulary, not meaning. Human approval is part of the design.
- The CRM side runs against Salesforce Developer Edition, whose storage is far too small for the 100k test,
  so that test used a fake CRM.
- Free-tier services: the API sleeps when idle, and GitHub starts scheduled runs late.

## Run it

```bash
git clone https://github.com/Om3zz3mO/signaldesk && cd signaldesk
pip install -r requirements-dev.txt && pip install --no-deps -e .
cp .env.example .env          # fill in your own values (never commit .env)
set -a; source .env; set +a
alembic upgrade head
python scripts/seed_reps.py
python scripts/run_pipeline.py
python scripts/run_scoring.py
python scripts/send_alerts.py --dry-run
pytest
```

Use Python 3.11 (the lock files are resolved for it). Needs a Postgres database (`DATABASE_URL`). Salesforce, Telegram and the LLM are optional
for the first steps; the variables are listed in `.env.example`. The Postgres tests run when
`TEST_DATABASE_URL` points at a local database whose name ends in `test`.

## Docs

- `docs/architecture.md`: data flow, ER diagram, what runs where
- `docs/icp-and-signals.md`: who the target customer is and why each signal matters
- `docs/data-and-compliance.md`: what data is used and stored
- `docs/runbook.md`: what to do when something breaks
- `docs/ml-experiments.md`, `docs/scaling.md`, `docs/agent-eval.md`, `docs/agent-v3-result.md`, `docs/agent-v3-preregistration.md`
- `docs/postmortem.md`: a real bug and how it was found
- `docs/demo.md`: a two-minute demo script
- `docs/scripts.md`: what every script in `scripts/` does

## Stack

Python 3.11, PostgreSQL (Neon), SQLAlchemy and Alembic, httpx with tenacity, FastAPI on Render,
GitHub Actions, Salesforce REST API, Telegram Bot API, Kaggle notebooks for the ML experiments,
and an OpenAI-compatible LLM endpoint for the agent. About 370 tests, including Postgres
integration tests in CI.

## Data sources and credit
Job data comes from the public API of [Arbeitnow](https://www.arbeitnow.com). Its terms (section 11) ask API users to link back to Arbeitnow.com and allow it to revoke API access at any time; every alert and note here links to the original post. Its general licence (section 2) allows personal, non-commercial use and forbids copying or public display of the site's materials, so this is a non-commercial portfolio project and **this repository contains no job-post descriptions or excerpts**: raw text stays in a private working folder and private datasets, and only job IDs (Arbeitnow URL slugs, which include the job title), labels and metrics are committed. Hacker News "Who is hiring" threads were used only for offline experiments; their terms were not checked. This is not legal advice.

## What I would do next
- Test on a second, independent Arbeitnow snapshot, with the hypotheses (an ISO-only ICP text, an
  embedding-then-LLM cascade) written down before running anything.
- Add a second labeller and tighten the guide for senior security roles that name no standard.
- Read Salesforce field history, so a deal that moves through two stages between polls is not missed.
- Re-audit the agent on more real accounts: the email subject takes the first role title, which
  is not always the most relevant post.
- Enrich company size, so the size rules in the score can fire.
