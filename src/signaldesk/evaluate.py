import math
from collections import Counter

Z = 1.96


def wilson(successes: int, n: int, z: float = Z) -> tuple[float, float]:
    """Wilson score interval for a proportion. Behaves sensibly even at zero successes."""
    if n <= 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _is_positive(row: dict, definition: str) -> bool:
    if definition not in ("strict", "inclusive"):
        raise ValueError(f"unknown definition: {definition!r}")
    return bool(int(row[definition]))


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator > 0 else None


def evaluate_flags(labels: list[dict], key: dict[str, dict], sampling: dict, definition: str):
    """Precision and recall of 'the rules flagged this post' against the gold labels.

    Precision comes from the flagged group. Recall needs the positives hiding among the
    unflagged posts, scaled up from the labelled unflagged sample to the whole snapshot.
    Intervals are Wilson intervals. The recall interval combines the extremes of both
    estimates, so it is conservative rather than an exact 95% interval.
    """
    flagged_n = flagged_pos = other_n = other_pos = 0
    for row in labels:
        positive = _is_positive(row, definition)
        if key[row["job_id"]]["stratum"] == "flagged":
            flagged_n += 1
            flagged_pos += positive
        else:
            other_n += 1
            other_pos += positive
    flagged_total = sampling["flagged_total"]
    unflagged_total = sampling["unflagged_total"]

    precision = _ratio(flagged_pos, flagged_n)
    precision_ci = wilson(flagged_pos, flagged_n)

    # True positives in the snapshot: exact when every flagged post was labelled.
    if flagged_n and flagged_n == flagged_total:
        tp = tp_lo = tp_hi = float(flagged_pos)
    else:
        tp = flagged_total * (flagged_pos / flagged_n if flagged_n else 0.0)
        tp_lo, tp_hi = (flagged_total * x for x in precision_ci)

    # False negatives: positives hiding among the unflagged posts.
    miss_rate = other_pos / other_n if other_n else 0.0
    miss_lo, miss_hi = wilson(other_pos, other_n)
    if other_n and other_n == unflagged_total:
        miss_lo = miss_hi = miss_rate
    fn, fn_lo, fn_hi = (unflagged_total * x for x in (miss_rate, miss_lo, miss_hi))

    return {
        "flagged_labeled": flagged_n,
        "flagged_positives": flagged_pos,
        "unflagged_labeled": other_n,
        "unflagged_positives": other_pos,
        "precision": precision,
        "precision_ci": precision_ci,
        "tp_estimate": tp,
        "fn_estimate": fn,
        "recall": _ratio(tp, tp + fn),
        "recall_ci": (_ratio(tp_lo, tp_lo + fn_hi), _ratio(tp_hi, tp_hi + fn_lo)),
        "prevalence": _ratio(tp + fn, flagged_total + unflagged_total),
    }


def flagged_label_counts(labels: list[dict], key: dict[str, dict]) -> dict[str, int]:
    return dict(Counter(r["label"] for r in labels if key[r["job_id"]]["rule_flagged"]))


def signal_breakdown(labels: list[dict], key: dict[str, dict]) -> dict[str, dict]:
    """For each rule type: how many flagged posts contain it, and how many were positive."""
    stats: dict[str, dict] = {}
    for row in labels:
        info = key[row["job_id"]]
        if not info["rule_flagged"]:
            continue
        for signal_type in filter(None, info["signal_types"].split(";")):
            entry = stats.setdefault(signal_type, {"flagged": 0, "strict": 0, "inclusive": 0})
            entry["flagged"] += 1
            entry["strict"] += int(row["strict"])
            entry["inclusive"] += int(row["inclusive"])
    return stats