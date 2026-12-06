# ML experiments

## Scope and honesty
- Gold set: 400 posts from ONE Arbeitnow snapshot (1,397 posts, one date), labelled by one person.
- There are no real "bought compliance" outcomes. Everything is measured against hand labels.
- Labels: 13 strong, 29 maybe, 349 none, 9 vendor. Positives are few, so intervals are wide.
- Strict = strong only. Inclusive = strong + maybe. Results are reported both ways.
- The sample is stratified (all 41 rule-flagged posts + 359 random unflagged), so recall is
  weighted by how many posts each labelled one represents.

## Baseline: keyword rules v1 (frozen)
| Definition | Precision (95% CI) | Recall (95% CI) |
|---|---|---|
| Strict | 32% (20-47%) | 100% (48-100%) |
| Inclusive | 83% (69-91%) | 53% (37-69%) |

- Flagged posts: 13 strong, 21 maybe, 7 vendor.
- The rules never missed a strong post in the sample, but miss about half of strong+maybe.
- Missed posts were security-adjacent roles with no named standard (IAM, MDM, SOC, audit).
- No TISAX mentions appeared in the snapshot, so this source says little about that standard.
- Rules stay frozen. Any change tuned on this gold set must be reported as such.

## Run 1: Qwen2.5-3B-Instruct, prompt v1 (frozen, written from the labelling guide)
| Definition | Precision (95% CI) | Recall (95% CI) |
|---|---|---|
| Strict | 32% (9-64%) | 38% (11-67%) |
| Inclusive | 64% (42-89%) | 35% (22-55%) |

- 0 parse errors in 400 posts. Intervals are bootstrap intervals; rules intervals are Wilson
  intervals, so overlaps are not an exact comparison.
- The model was conservative: it labelled 19 of 29 maybe posts as none and found 5 of 13 strong posts.
- It never predicted vendor (0 of 9). It called 4 vendors strong.
- It named the right standards exactly on 2 of 13 strong posts (overlap on 8).
- Result: this model and prompt do not beat keyword rules v1 as a detector. The prompt includes
  "choose none when torn", which may push it conservative. Any prompt change is tuned on the gold set.

## Run 2: Qwen2.5-7B-Instruct (4-bit), same frozen prompt v1
| Definition | Precision (95% CI) | Recall (95% CI) |
|---|---|---|
| Strict | 36% (18-56%) | 85% (60-100%) |
| Inclusive | 54% (38-71%) | 80% (64-95%) |

- 1 parse error in 400. Intervals are bootstrap intervals; rules intervals are Wilson.
- It found 11 of 13 strong posts (2 as maybe) and 22 of 29 maybe posts.
- Standard naming: exact match on 8 of 13 strong posts, overlap on all 13.
- Inclusive precision is lower than the rules because 10 posts labelled none were called maybe;
  all are unflagged, so each carries a sampling weight of about 3.8.
- Vendors: never predicted. 6 of 9 vendors were labelled strong. The hand-written blocklist
  still has to do that job, and 4 of its entries came from reading gold labels.
- Evidence quotes: 45 of 52 found verbatim (a floor, since shortened quotes count as misses).
- 11 of 29 maybe posts were called strong: either the model is generous or the strong/maybe
  line in the gold labels is unstable. A consistency recheck would tell.
- Reading: complementary to the rules. More recall, less precision. Only 13 strong posts, so
  strict-column differences are within noise.

## Comparison so far
| | Rules v1 | Qwen 3B | Qwen 7B |
|---|---|---|---|
| Inclusive precision | 83% | 64% | 54% |
| Inclusive recall | 53% | 35% | 80% |
| Strict recall | 100% | 38% | 85% |

## Evidence quotes (punctuation-insensitive check; "..." splits a quote into fragments)
- 7B: 46 of 52 exact, 6 missing. 3B: 36 of 43 exact, 5 close, 2 missing.
- No clearly invented quotes seen. Misses were truncated (parser capped evidence at 300 chars),
  stitched from several list items or sentences, or lightly reworded.
- Design consequence: only show a model quote to a rep after verifying it against the post.

## Run 3: Qwen2.5-7B (4-bit), frozen prompt v1, on 742 Hacker News posts (training pool)
- Pool: 12 monthly "Who is hiring" threads, 3,299 top-level posts, 1,894 after keeping only the
  newest post per company, 8 dropped because the company is in the gold set, 742 selected
  (371 broad security/compliance wording + 371 random). Mostly English.
- Weak labels: none 677, maybe 52, strong 11, vendor 2, parse errors 0.
- No gold labels exist for HN, so these labels are unverified. On the Arbeitnow gold set the same
  model had 54% inclusive precision, so a large share of the 63 positives are probably wrong.
- Only 11 strong examples: a strict classifier is not feasible. Target is the inclusive label.
