# Two-minute demo

The demo uses a synthetic company ("Demo Antriebstechnik GmbH", a fictional job post at a
`.example` URL), seeded just before. Everything else is real: the database, Salesforce, Telegram,
the model. Nothing is ever emailed.

## Before (not part of the two minutes)
- Seed the real rep: `python scripts/seed_reps.py`. Telegram open on a phone or second window.
- Salesforce: the Accounts tab open on All Accounts; the SignalDesk fields added to the Account page layout.
- Browser tabs: GitHub Actions (Daily pipeline), the API `/health` on Render, Salesforce.
- Terminal in the Codespace. Reset the last run: `python scripts/demo_seed.py --reset`.
- Do not seed early: the daily job would alert the account first.

## Script
| Time | Do | Say |
|---|---|---|
| 0:00 | show Actions: scheduled runs green; open `/health` | "A daily run ingests job posts, scores them, syncs to the CRM, alerts the right rep and polls deal changes. Every stage is safe to run twice, and a failure messages me." |
| 0:20 | `python scripts/demo_seed.py` | "To show it live I add one synthetic company: a TISAX mention and a Security Lead post." |
| 0:30 | `python scripts/sync_salesforce.py`, then the Salesforce account | "It lands in Salesforce by an external ID, with the score and the reasons." |
| 0:50 | `python scripts/send_alerts.py`, then Telegram | "The rep gets one message: who to call, and why. The same account is not alerted again unless its score rises by 10." |
| 1:05 | `python scripts/agent_brief.py --account "Demo Antriebstechnik"`, then `python scripts/agent_review.py` | "The agent writes a note and an email draft from the stored evidence only. The email's subject, offer and closing question are fixed by code." |
| 1:35 | press `a`, then the account's activity history in Salesforce | "I approve it, and the note appears in Salesforce. The email is never sent." |
| 1:50 | back to the terminal | "Limits: one labeller, 13 strong examples, rules beat the ML I tried, and the agent's checker needs a human." |

Optional beat (about 20 seconds): create an Opportunity on the demo account in Salesforce, then
`python scripts/poll_opportunities.py` and show the new stage-change event.

## After
`python scripts/demo_seed.py --reset`. The Salesforce account and its notes stay in the dev org.

## If something fails during the demo
| Symptom | What to do |
|---|---|
| no alert | the rep is at capacity or already alerted: run `--reset`, seed again, retry |
| `sent=0` on the sync | the account was already synced: reset clears the hash, run it again |
| the model call is slow or returns 429 | wait ten seconds and rerun the same command; briefs are cached |
| Salesforce 401 | the token expired: rerun the command, it re-authenticates once |
