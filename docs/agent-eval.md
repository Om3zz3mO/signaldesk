# Agent evaluation: grounded briefs (prompt v2, openai/gpt-oss-120b via Groq)

## What was tested
- 16 synthetic accounts (invented companies and facts, so no real data), each with a note
  (max 90 words) and a first-touch email (max 140 words): 32 texts, one run.
- Traps: single signal, title-only evidence, evidence spread over several posts (the Mozilla
  blur), German and French evidence, a nice-to-have mention, formatted numbers, a legitimate
  "breach" in the facts, no evidence at all, six signals at once.
- Automatic checks: standards, numbers, risky words and length against the facts (the email
  check also treats the offer line as a source), plus required and forbidden wording per case.
- Human audit: one auditor, blind to the checker result, counted the statements in each text
  that the facts do not support (offer sentence, placeholders and greetings excluded).

## Automatic results
- Notes: 16/16 passed first time. Emails: 15/16 first time, 1 retry (the "breach" case), 0 still flagged.
- Required evidence missing: 0. Average length 29.5 words (notes), 68.9 (emails).
- Forbidden wording first flagged 4 emails. All four were the evaluation's fault: the offer line
  names the standards, so every email contains them. After ignoring standard names in emails
  the count is 0 of 32 texts.

## Audit results
| | Texts | With unsupported statements | Statements |
|---|---|---|---|
| Notes | 16 | 1 | 1 |
| Emails | 16 | 6 | 6 |
| All | 32 | 7 (22%, Wilson 11-39%) | 7 |

- The checker passed all 32 texts and flagged none of these 7. It checks vocabulary, not meaning.
- 5 of the 7 are subject-line overclaims ("audit preparation", "audit work", "security and
  compliance work", "TISAX efforts"). One body error treats a documentation task as a "role"
  (blur case); one note calls an evidence excerpt a "job title".
- Passing the offer line to the checker as an allowed source lets all four standards in it
  appear anywhere in an email, so claims like "ISO 27001 and NIS2 audit preparation" cannot be caught.
- Predictions made before the run: the six-signal case would need a retry (wrong: it passed first
  time), blur cases would show attribution errors (partly: one, of a different kind), clean-looking
  texts would hide claims the checker cannot see (right: 7 of 32).
- Not recorded: what the first attempt of the one retried text got wrong.

## Limits
One auditor, who also wrote the prompts and the guide. Blind to the checker result but not to
the fact that a checker exists. The line between "unsupported" and "restated in other words" is
a judgement call, and it was not tested with a second auditor. 16 synthetic cases, one model,
one run. The cases were written before the run, but any change made from these results is
tested on them again, so they are no longer a clean test for v3.

## v3 candidates (not built or tested)
Subject line built in code from a template; offer sentence inserted verbatim by code, so the
model only writes the opening paragraph and the facts-only check applies to all of it; facts
labelled title versus excerpt and grouped by job post; no email for accounts without evidence.
Judge v3 on fresh cases, written before the run, and keep these 16 as a regression check.
