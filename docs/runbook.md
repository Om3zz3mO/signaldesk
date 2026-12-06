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
