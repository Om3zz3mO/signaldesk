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
