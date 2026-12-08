# Agent v3: pre-registration (written before any v3 text was generated)

## What changes from v2
Subject built in code from a role title ("Your {title} job post") or "Your recent job post".
The model writes one middle paragraph only; code adds greeting, the offer sentence (verbatim),
a fixed closing question and sign-off. The grounding check no longer treats the offer line as
an allowed source. Facts are grouped by job post and each line is labelled title or excerpt;
the prompts forbid combining items from different posts. Accounts without evidence get no brief.

## Baseline (v2, original 16 cases, audited)
Notes: 1 of 16 had an unsupported statement. Emails: 6 of 16 (5 of the 7 errors were in the
subject line). The checker passed all 32 texts and flagged none of the 7.

## Test
Same model (openai/gpt-oss-120b) and offer line. 12 fresh cases (N01-N12, written now, never
run) plus the original 16 as a regression check (seen: v3's design came from their errors).
One run, one auditor blind to the checker's verdicts. 52 texts (N08 and C12 are skipped).

## Decision rule (fixed now)
Switch the pipeline to v3 only if, on the 11 audited fresh cases, at most 2 of 11 emails AND at
most 2 of 11 notes contain an unsupported statement. Otherwise keep v2 and record v3 as a
negative result. With 11 texts per kind the intervals are wide: this is a decision rule, not
a significance claim.

## Predictions
1. No subject-line errors (the subject is built by code).
2. At least one attribution error across the multi-post fresh cases (N01, N05, N12).
3. At least one of N02 (boilerplate), N06 (nice-to-have) or N11 (recruiter) gets an unsupported
   statement in its note.
4. The checker still passes almost everything: at most 3 of 52 texts flagged after the retry.
5. Emails get longer than v2's mean (68.9 words) because of the fixed parts: mean 80 to 100.
6. Original 16 regression: at most 3 of 15 emails with unsupported statements.

## Not changed, not claimed
Notes are still free text by the model. The checker is still vocabulary-level. One auditor who
wrote the prompts. One model, one run.
