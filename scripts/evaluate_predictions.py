import csv
import json
import sys
from pathlib import Path

from signaldesk.evaluate import confusion, evaluate_predictions, standard_agreement
from signaldesk.gold import read_key
from signaldesk.gold_labels import read_labels_csv

KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")
SAMPLING = Path("gold/sampling.json")
BASELINE = Path("gold/baseline_rules_v1.json")
ORDER = ("strong", "maybe", "none", "vendor", "parse_error")


def pct(value):
    return "n/a" if value is None else f"{100 * value:.0f}%"


def interval(ci):
    return "n/a" if ci is None else f"{pct(ci[0])}-{pct(ci[1])}"


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, tuple | list):
        return [rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    return value


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python scripts/evaluate_predictions.py data/predictions_<name>.csv")
        return 1
    path = Path(sys.argv[1])
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    preds = {r["job_id"]: r["label"] for r in rows}
    standards = {r["job_id"]: r.get("standards", "") for r in rows}

    sampling = json.loads(SAMPLING.read_text(encoding="utf-8"))
    key = read_key(KEY)
    labels = read_labels_csv(LABELS)
    missing = sum(1 for r in labels if r["job_id"] not in preds)
    if missing:
        print(f"warning: no prediction for {missing} of {len(labels)} gold posts")
    parse_errors = sum(1 for label in preds.values() if label == "parse_error")

    results = {
        d: evaluate_predictions(labels, preds, key, sampling, d) for d in ("strict", "inclusive")
    }
    baseline = {}
    if BASELINE.exists():
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["metrics"]

    print(f"{path.name}: {len(rows)} predictions, {parse_errors} parse errors\n")
    print(f"{'':<11}{'model precision':<24}{'model recall':<22}{'rules v1 (p / r)':<18}")
    for name, r in results.items():
        model_p = f"{pct(r['precision'])} ({interval(r['precision_ci'])})"
        model_r = f"{pct(r['recall'])} ({interval(r['recall_ci'])})"
        base = baseline.get(name, {})
        rules = f"{pct(base.get('precision'))} / {pct(base.get('recall'))}"
        print(f"{name:<11}{model_p:<24}{model_r:<22}{rules:<18}")

    table = confusion(labels, preds)
    print("\nConfusion, unweighted (rows = your label, columns = model):")
    print(f"{'':<10}" + "".join(f"{c:>13}" for c in ORDER))
    for gold in ("strong", "maybe", "none", "vendor"):
        print(f"{gold:<10}" + "".join(f"{table.get((gold, c), 0):>13}" for c in ORDER))

    agreement = standard_agreement(labels, standards)
    print(f"\nStandard naming on your strong posts: {agreement}")

    nested: dict[str, dict[str, int]] = {}
    for (gold, pred), n in table.items():
        nested.setdefault(gold, {})[pred] = n
    out = Path(f"gold/eval_{path.stem}.json")
    payload = {
        "predictions": len(rows),
        "parse_errors": parse_errors,
        "metrics": results,
        "confusion": nested,
        "standard_agreement": agreement,
    }
    out.write_text(json.dumps(rounded(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nWrote {out} (counts only, no post text).")
    return 0


if __name__ == "__main__":
    sys.exit(main())