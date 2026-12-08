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
