import json
import sys
from pathlib import Path

from signaldesk.evaluate import evaluate_flags, flagged_label_counts, signal_breakdown
from signaldesk.gold import read_key
from signaldesk.gold_labels import read_labels_csv

KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")
SAMPLING = Path("gold/sampling.json")
OUT = Path("gold/baseline_rules_v1.json")


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.0f}%"


def interval(ci) -> str:
    return f"{pct(ci[0])}-{pct(ci[1])}"


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, tuple | list):
        return [rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    return value


def main() -> int:
    sampling = json.loads(SAMPLING.read_text(encoding="utf-8"))
    key = read_key(KEY)
    labels = read_labels_csv(LABELS)
    expected = sampling["sampled_flagged"] + sampling["sampled_unflagged"]
    if len(labels) != expected:
        print(f"warning: {len(labels)} labels but {expected} posts were sampled")

    results = {d: evaluate_flags(labels, key, sampling, d) for d in ("strict", "inclusive")}
    flagged_labels = flagged_label_counts(labels, key)
    signals = signal_breakdown(labels, key)

    print(f"Rules {sampling['rules_version']} against the gold set ({len(labels)} labelled)")
    print(f"Snapshot: {sampling['total_posts']} posts, {sampling['flagged_total']} flagged\n")
    print(f"{'definition':<12}{'precision (95% CI)':<26}{'recall (95% CI)':<22}")
    for name, r in results.items():
        precision = f"{pct(r['precision'])} ({interval(r['precision_ci'])})"
        recall = f"{pct(r['recall'])} ({interval(r['recall_ci'])})"
        print(f"{name:<12}{precision:<26}{recall:<22}")

    print("\nHow the flagged posts were labelled:", flagged_labels)
    for name, r in results.items():
        print(
            f"{name}: {r['flagged_positives']}/{r['flagged_labeled']} flagged posts positive; "
            f"{r['unflagged_positives']}/{r['unflagged_labeled']} unflagged posts positive "
            f"(about {r['fn_estimate']:.0f} missed in the snapshot)"
        )
    print("\nPer rule type (flagged posts containing it):")
    print(f"{'type':<16}{'posts':>6}{'strict':>8}{'inclusive':>11}")
    for name, s in sorted(signals.items(), key=lambda kv: -kv[1]["flagged"]):
        print(f"{name:<16}{s['flagged']:>6}{s['strict']:>8}{s['inclusive']:>11}")

    payload = {
        "rules_version": sampling["rules_version"],
        "sampling": sampling,
        "flagged_label_counts": flagged_labels,
        "metrics": results,
        "per_signal": signals,
    }
    OUT.write_text(json.dumps(rounded(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT} (counts only, no post text).")
    return 0


if __name__ == "__main__":
    sys.exit(main())