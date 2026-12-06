import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from signaldesk.evaluate import evaluate_predictions
from signaldesk.gold import read_key, weights_from_sampling
from signaldesk.gold_labels import read_labels_csv
from signaldesk.ml_eval import hybrid_predictions

EMB = Path("data/embeddings_e5small_v1.npz")
KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")
SAMPLING = Path("gold/sampling.json")
OUT = Path("gold/eval_hybrid_icp.json")
PRIMARY = 0.05  # declared before any result was seen
DEPTHS = (0.03, 0.05, 0.10)
DEFINITIONS = ("strict", "inclusive")


def pct(value) -> str:
    return "n/a" if value is None else f"{100 * value:.0f}%"


def pct_ci(value, ci) -> str:
    return pct(value) if ci is None else f"{pct(value)} ({pct(ci[0])}-{pct(ci[1])})"


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, tuple | list):
        return [rounded(v) for v in value]
    if isinstance(value, dict):
        return {str(k): rounded(v) for k, v in value.items()}
    return value


def main() -> int:
    if not EMB.exists():
        print(f"missing {EMB}: upload it to data/ first")
        return 1
    sampling = json.loads(SAMPLING.read_text(encoding="utf-8"))
    key = read_key(KEY)
    labels = read_labels_csv(LABELS)
    by_id = {r["job_id"]: r for r in labels}

    emb = np.load(EMB)
    gold_ids = [str(i) for i in emb["gold_ids"]]
    keep = [i for i, job in enumerate(gold_ids) if job in by_id]
    ids = [gold_ids[i] for i in keep]
    icp = emb["gold_icp"][keep].max(axis=1)
    flagged = [bool(key[j]["rule_flagged"]) for j in ids]
    extra_weight = weights_from_sampling(sampling)["unflagged"]

    def evaluate(preds):
        return {
            d: evaluate_predictions(labels, preds, key, sampling, d, n_boot=1000)
            for d in DEFINITIONS
        }

    rules_only = {j: ("strong" if f else "none") for j, f in zip(ids, flagged, strict=True)}
    results = {"rules_only": evaluate(rules_only)}
    details = {}
    for fraction in DEPTHS:
        name = f"hybrid_{round(100 * fraction)}pct"
        preds, tier2, threshold = hybrid_predictions(ids, flagged, icp, fraction)
        results[name] = evaluate(preds)
        picked = [j for j, t in zip(ids, tier2, strict=True) if t]
        details[name] = {
            "similarity_threshold": float(threshold),
            "picked": len(picked),
            "extra_posts_in_snapshot": float(len(picked) * extra_weight),
            "your_labels_of_picks": dict(Counter(by_id[j]["label"] for j in picked)),
        }

    primary = f"hybrid_{round(100 * PRIMARY)}pct"
    n_unflagged = sum(not f for f in flagged)
    print(f"Declared test: rules v1 flags + top {PRIMARY:.0%} of unflagged posts by ICP similarity")
    print(f"Gold set: {len(ids)} posts, weighted to the {sampling['total_posts']}-post snapshot\n")
    for d in DEFINITIONS:
        for name in ("rules_only", primary):
            r = results[name][d]
            print(
                f"{d:<10}{name:<12}precision {pct_ci(r['precision'], r['precision_ci']):<17}"
                f"recall {pct_ci(r['recall'], r['recall_ci']):<17}flags {r['predicted_positives']}"
            )
        print()
    main_detail = details[primary]
    print(
        f"Tier 2 picked {main_detail['picked']} of {n_unflagged} unflagged gold posts "
        f"(about {main_detail['extra_posts_in_snapshot']:.0f} extra posts in the "
        f"{sampling['total_posts']}-post snapshot)."
    )
    print(f"Your labels of those picks: {main_detail['your_labels_of_picks']}")

    print("\nDepth sensitivity (exploratory, not pre-declared), inclusive definition:")
    for name, info in details.items():
        r = results[name]["inclusive"]
        print(
            f"{name:<14}precision {pct_ci(r['precision'], r['precision_ci']):<17}"
            f"recall {pct_ci(r['recall'], r['recall_ci']):<17}"
            f"extra posts {info['extra_posts_in_snapshot']:.0f}"
        )

    payload = {"declared": primary, "results": results, "details": details}
    OUT.write_text(json.dumps(rounded(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT} (metrics only, no post text).")
    return 0


if __name__ == "__main__":
    sys.exit(main())