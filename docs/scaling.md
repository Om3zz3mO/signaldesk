# Scaling test: what breaks at 10x and 100x

## Setup
- Synthetic job posts (generator: `src/signaldesk/bench.py`), 20% repeat companies, run through the
  real pipeline code. Local Postgres 16 in Docker on a 2-CPU Codespace, `FakeCRM`, fake Telegram sender.
- Sizes: 1k, 10k, 100k posts. Ingest had a 120 s budget; remaining posts were bulk-loaded
  (exact-name merges only) so later stages ran at full size.
- "Projected" = measured time + queries x 51 ms. 51 ms is the median round trip from the
  Codespace to Neon (a GitHub runner may differ). Local queries cost about 1 ms, so counting
  queries is what predicts production behaviour.
- Raw results: `docs/scale_before.json`, `scale_after1.json`, `scale_after2.json`, `scale_after3.json`.

## Result at 100,000 posts (about 86,000 accounts)
| Stage | Before | After | What changed |
|---|---|---|---|
| score | 9.3 min, 258,790 queries (projected 3.7 h) | 8.4 s, 21 queries (9 s) | one set-based pass instead of 3 queries per account |
| sync (first run) | 104 s, 172,531 queries (projected 2.4 h) | 15 s, 437 queries (37 s) | plain rows instead of ORM objects, one bulk UPDATE per 200-account batch |
| alerts | 57 s, 72,122 queries (projected 61 min) | 20 s, 284 queries (34 s) | stop scanning once every rep is at capacity |
| poll (2,000 changes) | 31 s | 8.0 s | index on `(crm_type, crm_id)`; still 2 queries per change |
| ingest into a full table (1,000 posts) | 68 rows/s | 104 rows/s | prefix index (`text_pattern_ops`) for the first-word blocking lookup; plan went from a 14.5 ms seq scan to a 0.17 ms index scan |

1k and 10k results are in the JSON files.

## Predictions versus outcomes
- Score and alerts scaled badly as predicted. Sync cost 2 queries per account, not the 1 I predicted,
  and score cost 3, not 2.
- I predicted ingest would slow faster than linearly. On a cold table it did not: the rate was flat
  (126 to 141 rows/s, 8.6 queries per post) from 1k to 15k accounts. It did slow on a full table
  (68 rows/s at 86k accounts), and the cause was the missing prefix index.
- Unexplained: scoring got slower per account at 100k although its query count was constant.
  The set-based rewrite removed it, so I never isolated the cause.
- Controls drifted 15 to 30% slower between two runs with no relevant code change (noise or index
  write cost, not separated). Differences under about 30% in these tables should not be trusted.

## Not fixed
- Ingest costs 8.6 round trips per flagged post (about 40 s for the ~85 flagged posts of a
  normal day). Loading account names into memory once per run would remove most of them.
- Poll still makes 2 queries per changed opportunity. Fine for a handful of changes a day.
- The fuzzy comparison still runs in Python; hot first words (about 2% of accounts each) load a
  few thousand candidates. `pg_trgm` is the next step if that ever shows up in real data.

## Caveats
- One run per configuration. Synthetic names, local database, one machine.
- The 100k ingest timing covers only the first ~15k posts. The 86k accounts (not 80k) come from
  the bulk loader merging exact names only.
- The CRM side was measured against `FakeCRM`. Salesforce Developer Edition has small storage and a
  daily API limit (check the figures in your org), so 100k accounts cannot live there.
- The real database holds about 35 accounts. This test measures headroom, not today's load.
