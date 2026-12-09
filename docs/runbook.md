# Runbook

## Daily pipeline
- Runs daily via `.github/workflows/daily.yml`. A failure sends a Telegram message with a link to the run.
- On failure: open the linked run, read the last JSON log lines (each has a `run_id`),
  then check `pipeline_runs` and `failed_records` in Neon.
- Re-running is always safe: ingest, scoring, sync, alerts and polling are all idempotent.
  Use Actions, Daily pipeline, Run workflow.

## Health endpoints (Render)
- `/health/live`: process is up, touches nothing. Render polls this one.
- `/health`: checks the database and shows `last_ingest_success`. Check it by hand.
  Do not point an uptime monitor at `/health` every few minutes: it keeps Neon awake.

## Free-tier behaviour
- The Render service sleeps after 15 minutes without traffic. The first request afterwards is slow.
- Neon also suspends idle compute, so the first database call after a pause can take a moment.
- Render's filesystem is ephemeral. Nothing is stored on the instance; all state lives in Neon.

## Secrets
Rotate on suspicion of a leak, and always before making the repo public:
Salesforce client secret, Telegram bot token, Neon password, Kaggle key.
Update them in Codespaces secrets, Actions secrets and the Render environment.

## Scheduled workflow
Scheduled workflows in public repos can be disabled after a period without repository
activity (verify the current rule). If the daily run stops, re-enable it in the Actions tab.

## Dependencies
- Deploys and CI install from `requirements.txt` and `requirements-dev.txt` (exact versions,
  resolved for Python 3.11, the version Render and CI use).
- To update: add `--upgrade` to the two `uv pip compile` lines in `.github/workflows/lock.yml`,
  run it from the Actions tab (it commits the new files), pull, run the tests, push.
  The Codespace cannot reach PyPI through `uv`, which is why the lock is built on GitHub.
- After adding a dependency to `pyproject.toml`, rerun that workflow; `tests/test_lockfiles.py`
  fails if you forget.
- The weekly "Dependency drift" workflow tests the newest releases; a red run means an upstream
  release broke something, not that production is affected.

## Scheduling reality
- GitHub starts scheduled workflows late (observed: 9 to 12 hours after the 05:17 UTC cron).
  Treat the schedule as "once a day, at a time GitHub chooses". Every stage is idempotent.
- A workflow that never starts sends no failure alert, so `stale.yml` checks daily that a
  successful ingest happened in the last 36 hours and sends a Telegram message if not.
  It runs on the same platform, so it cannot catch GitHub pausing all schedules at once.
- `/health` also shows `last_ingest_success`.

## Failure guide
| Symptom | Likely cause | What to do |
|---|---|---|
| Telegram: "daily run FAILED" | any stage raised an error | open the linked run, read the last JSON log lines (each has a `run_id`), check `pipeline_runs` and `failed_records` in Neon |
| "source returned no posts" | the job board changed or is down | open the API in a browser; the run is deliberately treated as failed |
| `authentication failed` from Salesforce | wrong or expired client secret, or the External Client App policy changed | check the three `SF_*` secrets in Actions; rotate the secret if in doubt |
| `REQUEST_LIMIT_EXCEEDED` or "stopping at N/M daily API calls" | the Salesforce daily limit | wait for the 24-hour window; the sync resumes where it left off |
| Telegram warning: "some records failed" | a `partial` run | `select * from failed_records order by id desc limit 20;` |
| alert step fails with an "empty secret" message | the secret exists in Codespaces but not in Actions | add it under Settings, Secrets, Actions |
| first request to the API is slow | the free tier was asleep | wait up to a minute |
| no run for more than a day | GitHub delayed or paused the schedule | check the Actions tab; the stale-run check messages you after 36 hours |

## Manual operations
Run inside a Codespace after exporting the environment variables:
`python scripts/run_pipeline.py`, `python scripts/run_scoring.py`, `python scripts/sync_salesforce.py`,
`python scripts/send_alerts.py --dry-run`, `python scripts/poll_opportunities.py`. Everything is idempotent.
The agent: `python scripts/agent_brief.py --top 3`, then `python scripts/agent_review.py`.

## Where secrets live
Codespaces secrets (development), Actions secrets (scheduled jobs) and Render environment variables
(the API). They are separate lists: a secret in one is not visible in the others.
