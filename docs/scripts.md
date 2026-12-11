# Scripts

Run them from the repository root with the environment variables from `.env.example` set.
Scripts marked (data) read raw job-post text that is not in this repository (see
`data-and-compliance.md`); they work on your own export, and `export_gold_pool.py` re-fetches the
live feed, so a rebuilt gold set would contain different posts.

## Daily operations
| Script | What it does |
|---|---|
| `daily.py` | the scheduled job: ingest, score, CRM sync, alerts, deal poll |
| `run_pipeline.py` | ingest only: fetch Arbeitnow (5 pages), extract signals, dedupe |
| `run_scoring.py` | score accounts that have signals |
| `sync_salesforce.py` | push new or changed scores to Salesforce |
| `send_alerts.py` | send Telegram alerts (`--dry-run` previews without sending) |
| `poll_opportunities.py` | record Salesforce Opportunity stage changes |
| `check_stale.py` | used by `stale.yml`: alert if no successful ingest in 36 hours |
| `seed_reps.py` | create the real rep and two fake reps |

## Agent
| Script | What it does |
|---|---|
| `agent_brief.py` | generate a note and email draft (`--top N`, `--account NAME`, `--dry-run`) |
| `agent_review.py` | review drafts and approve or reject (`--list` only shows them) |
| `demo_seed.py` | add (or `--reset` remove) the synthetic demo account |
| `eval_agent.py` | run the agent evaluation on the synthetic cases and build the audit workbook |
| `import_agent_audit.py` | join the human audit counts with the generated texts |

## Gold set and evaluation
| Script | What it does |
|---|---|
| `export_gold_pool.py` (data) | sample posts and write the labelling workbook and sealed key |
| `import_gold_labels.py` | validate the labelled workbook and write `gold/labels.csv` |
| `export_recheck.py`, `import_recheck.py` | the blind re-label of 30 posts and its comparison |
| `evaluate_rules.py` | keyword rules against the gold labels, weighted for the sampling |
| `evaluate_predictions.py` | score a model's predictions CSV the same way |
| `evaluate_hybrid.py` | the rules-plus-top-5%-similarity test |
| `train_eval_ml.py` | ICP similarity and logistic regression, ranking quality |
| `check_evidence.py` | check that a model's evidence quotes appear in the post |
| `review_misses.py`, `review_picks.py` | print the posts the rules missed and the false picks (job titles in the output) |
| `summarize_hn_labels.py` | label counts of the Hacker News weak labels |
| `export_kaggle_input.py`, `export_hn_pool.py` | write the input files for the Kaggle notebooks |
| `try_signals.py` | run the signal rules on live posts and print counts |

## Performance and publishing checks
| Script | What it does |
|---|---|
| `scale_test.py` | 1k, 10k and 100k benchmark on a local throwaway Postgres (refuses other databases) |
| `scan_history.py` | scan all git history for secrets, data files and notebook outputs |
| `scan_post_text.py` (data) | check that no committed line repeats 8 consecutive words of a real post |

## Connectivity checks
| Script | What it does |
|---|---|
| `llm_smoke.py`, `sf_smoke.py`, `ping_db.py` | one call each to the LLM, Salesforce and the database |
| `sf_query.py` | run a SOQL query against Salesforce and print the result |
