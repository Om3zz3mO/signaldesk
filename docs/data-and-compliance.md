# Data and compliance

## In three lines
1. Only public job-post text and synthetic data are used; there is no real personal data.
2. Contacts are generated and flagged synthetic (a database constraint enforces it); the CRM is a
   throwaway Salesforce Developer Edition org.
3. Raw post text never goes into git; only counts, job IDs, labels and metrics do.

## What is stored, and where
| Data | Where | Notes |
|---|---|---|
| Company names, domains, country guess | Postgres (Neon) | companies, not people |
| Evidence snippets and post URLs | Postgres, Salesforce notes | short excerpts of public job posts |
| Scores, alert and brief events | Postgres | no personal data |
| Raw post text (gold set, Hacker News pool) | `data/` in the Codespace, private Kaggle datasets | gitignored; never committed |
| Gold labels and sampling statistics | `gold/` in git | job IDs and labels only |
| Synthetic agent test cases | `docs/` in git | invented companies |

## Sources
- Arbeitnow's public job-board API (the pipeline).
- Hacker News "Who is hiring" threads via Algolia (ML experiments only, never the pipeline). Comments
  can contain a poster's name or contact email; they are kept in `data/` and in a private Kaggle dataset.
- **Terms of use (read from the primary source, 2026-12-10).** Section 11 of Arbeitnow's terms covers the API: it is provided as is, users agree to link back to Arbeitnow.com, and Arbeitnow may revoke API access at any time. Section 2, the website's general licence, allows personal non-commercial use only and forbids copying, mirroring or public display of its materials; it is unclear to me whether it also covers API data. This repository is a non-commercial portfolio project, links back to Arbeitnow in the README and in every alert, and contains no job-post descriptions or excerpts (checked against the raw posts before publishing); job IDs are Arbeitnow URL slugs, which include the job title. Hacker News terms were not checked: its data was used only for offline experiments.

## The LLM
The agent sends company names and short public job-post excerpts to an OpenAI-compatible endpoint
(Groq free tier). Free tiers may use prompts to improve their models, so nothing private is ever sent.
Contacts are synthetic and never leave the database.

## Secrets
Salesforce, Telegram, Neon, Groq and Kaggle credentials live in Codespaces, Actions and Render
secrets, never in git. Rotate them before making the repository public (see the runbook).

## Limits of this note
This is a description of a portfolio project, not legal advice. A real deployment would need a data
processing review, a retention policy and a check of each source's terms.
