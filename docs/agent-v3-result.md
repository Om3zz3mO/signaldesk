# Agent v3 result (pre-registered; see agent-v3-preregistration.md)

## Decision: adopted. The rule was met, but only just for emails.
| Texts with an unsupported statement | v2 (original 16) | v3 original 15 (seen) | v3 fresh 11 |
|---|---|---|---|
| Notes | 1 of 16 | 0 of 15 | 0 of 11 (Wilson 0-26%) |
| Emails | 6 of 16 | 1 of 15 | 2 of 11 (5-48%) |
Rule: at most 2 of 11 fresh notes and at most 2 of 11 fresh emails. Notes 0, emails 2: met, with
the emails exactly at the limit. v3's design used the v2 errors, so the original 16 are a
regression check, not a clean test; the fresh 11 are the clean test.

## What the audit found
- Subject-line overclaims (5 of v2's 7 errors) are gone: the subject is built in code.
- All 6 unsupported statements are in 3 emails: "experience with X" turned into "requirement"
  (N05, C07, N07), excerpts called "roles" (N05), and "on your site" invented while the website
  was unknown (C07). Date formats also varied ("December 5, 2026").
- The checker passed 50 texts; 3 of them (6 statements) were unsupported. It flagged 2 texts
  after the retry and both were fine on reading. 11 texts needed a retry; 9 were notes.
- Skipped by design: 2 accounts without evidence (C12, N08).

## Predictions
1 held, 2 held (as a different error), 3 not held, 4 held, 5 missed (mean 69.7 words, not 80-100), 6 held.

## After the audit (tuned from these results, not judged on them)
Added a check that flags requirement-style words in an email paragraph unless the facts use them.

## Limits
One auditor who wrote the prompts, blind to the checker's verdicts. 11 fresh cases per kind, one
model, one run; the intervals are wide. The notes are still free text. The checker is vocabulary-level.

## First live brief on real data, and two post-audit changes
- The first v3 brief for a real account (Mozilla) was structurally correct and attributed
  standards to the right post, but the note said the frameworks were "required" (the excerpt
  said "knowledge of ... such as"), and a post title that exists only in the URL slug appeared
  as if it were in the facts. 0 of 26 audited notes had unsupported statements, so this is one
  real-data example, not a rate: the audit used short synthetic excerpts.
- Changes made after seeing it: the requirement check now also applies to notes, and URLs are
  no longer shown to the model (stored facts keep them). Prompt version v3.1. Not re-audited.
