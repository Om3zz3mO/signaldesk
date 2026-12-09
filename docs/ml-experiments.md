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

## Run 4: e5-small embeddings (ICP similarity, logistic regression on HN weak labels)
Features: multilingual-e5-small, mean over up to 8 chunks per post, plus best-chunk similarity to
3 ICP descriptions (written before any gold results). Regression: C chosen by cross-validation
on the 742 HN posts only (cv AP 0.46 vs 0.08 random). Gold labels used only to test.

Weighted ranking quality on the gold set, inclusive definition (AUC, 95% bootstrap CI):
rules 0.76 (0.69-0.87) | Qwen 7B 0.89 (0.81-0.96) | ICP best of 3 0.89 (0.83-0.93)
| ICP iso27001_midmarket 0.90 (0.83-0.95) | e5 + logistic regression 0.92 (0.89-0.95).
Strict: rules 0.99, Qwen 0.99, ICP and regression 0.93 (13 strong posts: noise-level differences).

- Embeddings rank better than keyword rules for strong+maybe, but zero-shot ICP matching is
  about as good as the trained classifier, so training on 63 noisy weak labels added little.
- Threshold chosen on HN transferred badly: it flags about 1 in 4 unflagged posts. Inclusive
  precision 20-23% (recall 68-83%) vs rules 83% (53%). Ranking is good, calibration is not:
  the HN pool is enriched for security wording. No threshold was tuned on the gold set.
- By language: the advantage appears only in English (AUC 0.93 vs 0.77, 32 positives). German,
  French and Dutch have 3-4 positives each, so transfer to them is untested.
- Limits: 13 strong posts, one snapshot, one labeller, weak labels with unknown noise.

## Run 5: hybrid (rules v1 + top 5% of unflagged posts by zero-shot ICP similarity)
Declared before seeing results; the similarity cut-off comes from the unflagged posts themselves,
not from HN (the calibration failure in Run 4). Depth 3% and 10% are exploratory.

| Inclusive | Precision (95% CI) | Recall (95% CI) |
|---|---|---|
| Rules v1 only | 83% (71-95%) | 53% (39-75%) |
| Rules + top 5% ICP | 38% (27-52%) | 65% (48-86%) |

- Tier 2 picked 18 of 359 unflagged gold posts: 16 labelled none, 2 maybe, 0 strong. In the
  1,397-post snapshot that is about 68 extra posts, of which about 8 are real.
- Costs about 45 points of precision for about 12 points of recall (intervals overlap).
- Strict recall "100%" has a degenerate bootstrap interval (no strong post is unflagged); the
  Wilson interval from the rules baseline (48-100%) is the honest one.
- Decision: not shipping the embedding tier. It would add a torch dependency to the daily job
  for a net loss in precision. Rules remain the production detector.
- What the ML track found: embeddings and an LLM both rank strong+maybe posts better than keyword
  rules (AUC 0.89-0.92 vs 0.76), but turning a ranking into a good cut-off fails without labelled
  data from the real source. The vendor class was never predicted, so the blocklist stays.
- Future work: a second Arbeitnow snapshot as an independent test set before any further tuning.

## Consistency recheck (30 posts relabelled blind from a shuffled sheet)
Sample weighted to the hard cases: 10 strong, 12 maybe, 6 none, 2 vendor. A short gap since the
first pass means memory may inflate agreement, so read this as an upper bound. One labeller.

| First label | Same again | Moved |
|---|---|---|
| strong (10) | 10 | none |
| maybe (12) | 8 | 3 to strong, 1 to none |
| none (6) | 6 | none |
| vendor (2) | 2 | none |

- Exact agreement 26/30 (87%, Wilson 70-95%); strict 90%; inclusive 97%. Standards identical on
  18 of 21 posts positive both times.
- The strong/maybe boundary is the unstable part: 3 of 12 maybes became strong on the second
  pass (about 25%, interval roughly 9-53%). Qwen 7B called 4 of the same 12 strong, and 11 of 29
  maybes overall, so the model's extra "strong" calls are close to the size of the labeller's
  own noise (12 posts: not conclusive).
- The three flips were senior security or compliance ownership roles with no named standard.
- Post-hoc sensitivity, not used for anything else: counting those 3 as strong gives rules-only
  strict precision about 37% and strict recall about 80% (Airwallex is unflagged), instead of
  32% / 100%. The 17 maybes not rechecked could shift it further. Inclusive results are
  the headline numbers. Original labels are kept as the gold set.
- Guide change for a future snapshot only: senior ownership of security or compliance = strong
  even without a named standard; a standard as a nice-to-have in a non-security role = maybe.

## Post-hoc review of the 18 tier-2 picks (descriptive; nothing was tuned from it)
My stated expectation was "security jobs without a compliance angle". The data mostly contradict it.
- 3 of 18 picks have a security-sounding title (2 of them are the real maybes); the other 15 are
  sales, marketing, product and engineering roles, all labelled none. For comparison, 7 of 359
  unflagged posts have such a title.
- 13 of 18 picks came from the soc2_saas ICP text and all 13 were none. The iso27001_midmarket text
  gave 5 picks, 2 real (interval about 12-77%). The SOC 2 text describes a company type, so it
  likely matches generic SaaS boilerplate; the ISO text describes a role. Not tested further.
- All 18 picks are English (about 60% of the gold set is), consistent with English-only ICP texts.
- Qwen 7B agreed with the labeller on 16 of 18 picks and kept 4 (the 2 real, 2 borderline).
  A cascade (embedding ranker, then LLM check) would give roughly 74% precision / 65% recall on this
  sample, but that is arithmetic on 4 posts chosen after seeing the picks: a hypothesis for a
  fresh snapshot. It also needs a GPU step the free production stack does not have.
- Not changed: rules v1, the ICP texts, the 5% depth.

## Conclusions
- **Rules stay in production.** They are the only detector with a usable precision (83% for strong+maybe).
- **Models rank better but cannot be cut.** For strong+maybe, weighted AUC on the gold set: rules 0.76,
  Qwen 7B 0.89, ICP similarity 0.89, e5 + logistic regression 0.92. Training on 63 noisy weak labels added
  almost nothing over three ICP descriptions. A cut-off chosen on the Hacker News pool transferred
  badly (20-23% precision) and a rules-plus-top-5% hybrid cost about 45 points of precision for 12 of recall.
- **The strong/maybe boundary is soft, for the labeller too**: 3 of 12 maybes became strong on a blind
  re-label, close to how often Qwen 7B made the same call.
- **Neither LLM ever predicted "vendor"**, so the hand-written blocklist stays.
- **Hypotheses, written down before any test, for a fresh snapshot:** an ISO-only ICP description (2 of its
  5 picks were real), and a cascade of embedding ranker then LLM check (about 74% precision and 65% recall
  on four posts chosen after the fact), which would need a GPU step the free stack does not have.
- **What would change the answer:** a second, independent Arbeitnow snapshot as a clean test set, more
  strong examples (there were 13), and a second labeller.
