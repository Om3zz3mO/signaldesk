# Postmortem: the deal-change poller saw nothing (2026-12-05)

## Summary
The poller that records Salesforce Opportunity stage changes returned zero rows for a test
opportunity that existed and was visible to the API. The cause was an assumption about a Salesforce
field, written into both the query and the test data. Found and fixed within a few minutes.

## Impact
None outside testing. It happened while building the poller, against a Developer Edition org.

## Timeline (UTC, 2026-12-05)
- 21:26:14 A test opportunity is created in Salesforce.
- 21:26:23 First poll: fetched=0, new=0.
- Next A direct query showed the opportunity with `LastStageChangeDate: null`.
- 21:30:20 After the fix: fetched=1, new=1 (first event, stage Prospecting).
- 21:32:01 The stage was changed to Qualification: fetched=1, new=1. Two rows for the account in Neon.

## Root cause
The poller filtered on `LastStageChangeDate > watermark`. That field stays empty until the stage
changes for the first time after creation, so a new opportunity never matched. My contract test
used a recorded response in which the field was filled in, so the unit tests passed: the fixture
copied my assumption instead of testing it.

## Why it was quick to find
The poll logged its counts, and a one-off script (`scripts/sf_query.py`) could run any query
against the real org. One query showed the record and the null field.

## Fix
- Filter on `SystemModstamp` (set on creation and on every edit); take the event time from
  `LastStageChangeDate`, falling back to `CreatedDate`.
- A unique key on (opportunity, stage, change time) discards the repeats that edits to other fields produce.
- Added a test whose fixture has the field set to null.

## What went right, partly by luck
The empty poll counted as a success and moved the watermark forward. The opportunity was still
picked up because the next poll starts five minutes before the last one (an overlap I had added for
other reasons). Without that overlap, the opportunity would have been missed until it was edited again.

## Limits that remain
The query returns each opportunity's current state, not its history: a deal that moves through two
stages between two polls shows only the latest. Reading Salesforce's field history would fix that.

## Lessons
1. A mock records what I believe, not what the system does. Run each new integration once against the
   real system and compare it with the fixture.
2. Put the awkward cases (null fields, repeats, missing data) in the fixtures.
3. Keep a small overlap window and a unique key together: the overlap prevents gaps and the key prevents duplicates.

## Other incidents, in short
- Failure alerts did not arrive (HTTP 404): the Telegram token was a Codespaces secret but not an
  Actions secret. The alert step now says which secret is empty.
- CI failed on import ordering while it passed locally: the two classified the project's own package
  differently. Fixed by naming it in the ruff config.
- Scale test: scoring and syncing issued 2 to 3 queries per account, and name lookups scanned the whole
  table. Fixed with set-based queries and prefix indexes (`scaling.md`).
- Agent v2 wrote claims the facts did not support and the checker caught none (`agent-eval.md`).
