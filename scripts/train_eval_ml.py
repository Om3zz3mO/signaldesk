import csv
import json
import sys
from pathlib import Path

import numpy as np

from signaldesk.evaluate import evaluate_predictions
from signaldesk.gold import read_key, weights_from_sampling
from signaldesk.gold_labels import read_labels_csv
from signaldesk.ml_eval import (
    best_f1_threshold,
    choose_c,
    cv_probabilities,
    make_model,
    rule_post_score,
    score_report,
    weighted_auc_ap,
)

EMB = Path("data/embeddings_e5small_v1.npz")
HN_PRED = Path("data/predictions_hn_qwen7b_v1.csv")
GOLD_PRED = Path("data/predictions_qwen7b_v1.csv")
KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")
SAMPLING = Path("gold/sampling.json")
BASELINE = Path("gold/baseline_rules_v1.json")
OUT = Path("gold/eval_ml_e5small_v1.json")
DEFINITIONS = ("strict", "inclusive")


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pct(value) -> str:
    return "n/a" if value is None else f"{100 * value:.0f}%"


def pct_ci(value, ci) -> str:
    return pct(value) if ci is None else f"{pct(value)} ({pct(ci[0])}-{pct(ci[1])})"


def num_ci(value, ci) -> str:
    return f"{value:.2f}" if ci is None else f"{value:.2f} ({ci[0]:.2f}-{ci[1]:.2f})"


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, tuple | list):
        return [rounded(v) for v in value]
    if isinstance(value, dict):
        return {str(k): rounded(v) for k, v in value.items()}
    return value


def main() -> int:
    for path in (EMB, HN_PRED):
        if not path.exists():
            print(f"missing {path}: upload it to data/ first")
            return 1
    sampling = json.loads(SAMPLING.read_text(encoding="utf-8"))
    key = read_key(KEY)
    labels = read_labels_csv(LABELS)
    by_id = {r["job_id"]: r for r in labels}

    emb = np.load(EMB)
    hn_ids = [str(i) for i in emb["hn_ids"]]
    hn_labels = {r["job_id"]: r["label"] for r in read_csv(HN_PRED)}
    missing = [i for i in hn_ids if i not in hn_labels]
    if missing:
        print(f"{len(missing)} HN posts have no weak label, e.g. {missing[0]}")
        return 1
    y_hn = np.array([int(hn_labels[i] in ("strong", "maybe")) for i in hn_ids])
    x_hn = np.hstack([emb["hn_mean"], emb["hn_icp"]])
    icp_names = [str(n) for n in emb["icp_names"]]

    gold_all = [str(i) for i in emb["gold_ids"]]
    keep = [i for i, job in enumerate(gold_all) if job in by_id]
    ids = [gold_all[i] for i in keep]
    x_gold = np.hstack([emb["gold_mean"], emb["gold_icp"]])[keep]
    icp_gold = emb["gold_icp"][keep]
    y = {d: np.array([int(by_id[j][d]) for j in ids]) for d in DEFINITIONS}
    stratum_weights = weights_from_sampling(sampling)
    strata = np.array([key[j]["stratum"] for j in ids])
    w = np.array([stratum_weights[s] for s in strata])
    langs = np.array([by_id[j]["language"] for j in ids])

    # Everything below is chosen on the HN weak labels only. Gold labels are used to test.
    best_c, cv_results = choose_c(x_hn, y_hn)
    oof = cv_probabilities(x_hn, y_hn, best_c)
    thr_lr = best_f1_threshold(y_hn, oof)
    thr_icp = best_f1_threshold(y_hn, emb["hn_icp"].max(axis=1))
    p_lr = make_model(best_c).fit(x_hn, y_hn).predict_proba(x_gold)[:, 1]

    scorers = {
        "rules (post score)": np.array(
            [rule_post_score(key[j]["signal_types"]) for j in ids], dtype=float
        )
    }
    if GOLD_PRED.exists():
        qwen = {r["job_id"]: r["label"] for r in read_csv(GOLD_PRED)}
        ordinal = {"strong": 2.0, "maybe": 1.0}
        scorers["Qwen 7B (ordinal)"] = np.array([ordinal.get(qwen.get(j, ""), 0.0) for j in ids])
    for k, name in enumerate(icp_names):
        scorers[f"ICP {name}"] = icp_gold[:, k]
    scorers["ICP best of 3"] = icp_gold.max(axis=1)
    scorers["e5 + logistic regression"] = p_lr
    reports = {
        name: {d: score_report(y[d], s, w, strata) for d in DEFINITIONS}
        for name, s in scorers.items()
    }

    prevalence = {d: float((w * y[d]).sum() / w.sum()) for d in DEFINITIONS}
    print(
        f"HN training pool: {len(y_hn)} posts, "
        f"{int(y_hn.sum())} weak positives (strong or maybe)"
    )
    print(
        f"logistic regression: C={best_c}, cross-validated average precision "
        f"{cv_results[best_c]:.2f} (a random scorer would get {y_hn.mean():.2f})"
    )
    print(f"\nGold set: {len(ids)} posts, weighted to the {sampling['total_posts']}-post snapshot")
    print(
        "AUC: 0.50 = random, 1.00 = perfect. AP is compared with the share of positives "
        f"({prevalence['strict']:.1%} strict, {prevalence['inclusive']:.1%} inclusive).\n"
    )
    print(f"{'scorer':<28}{'strict AUC':<21}{'AP':<7}{'inclusive AUC':<21}{'AP':<7}")
    for name, rep in reports.items():
        cells = []
        for d in DEFINITIONS:
            r = rep[d]
            if r is None:
                cells += ["n/a", "n/a"]
            else:
                cells += [num_ci(r["auc"], r["auc_ci"]), f"{r['ap']:.2f}"]
        print(f"{name:<28}{cells[0]:<21}{cells[1]:<7}{cells[2]:<21}{cells[3]:<7}")

    baseline = {}
    if BASELINE.exists():
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["metrics"]
    operating = {}
    print("\nAt a threshold chosen on the HN weak labels (best F1 there), versus rules v1:")
    for name, scores, thr in (
        ("ICP best of 3", scorers["ICP best of 3"], thr_icp),
        ("e5 + logistic regression", p_lr, thr_lr),
    ):
        preds = {j: ("strong" if s >= thr else "none") for j, s in zip(ids, scores, strict=True)}
        operating[name] = {"threshold": float(thr)}
        for d in DEFINITIONS:
            r = evaluate_predictions(labels, preds, key, sampling, d, n_boot=1000)
            operating[name][d] = r
            base = baseline.get(d, {})
            print(
                f"{name:<26}{d:<10}precision {pct_ci(r['precision'], r['precision_ci']):<18}"
                f"recall {pct_ci(r['recall'], r['recall_ci']):<18}"
                f"flags {r['predicted_positives']:<4}rules v1: "
                f"{pct(base.get('precision'))} / {pct(base.get('recall'))}"
            )

    lang_scorers = ("rules (post score)", "e5 + logistic regression")
    print("\nBy language (inclusive definition, weighted AUC, shown only with 5+ positives):")
    header = f"{'language':<10}{'posts':>6}{'positives':>11}   "
    print(header + "".join(f"{n:<28}" for n in lang_scorers))
    by_language = {}
    for lang in sorted(set(langs)):
        mask = langs == lang
        positives = int(y["inclusive"][mask].sum())
        cells, entry = [], {"posts": int(mask.sum()), "positives": positives}
        for name in lang_scorers:
            result = None
            if positives >= 5:
                result = weighted_auc_ap(y["inclusive"][mask], scorers[name][mask], w[mask])
            entry[name] = None if result is None else result[0]
            cells.append("-" if result is None else f"{result[0]:.2f}")
        by_language[lang] = entry
        row = f"{lang:<10}{int(mask.sum()):>6}{positives:>11}   "
        print(row + "".join(f"{c:<28}" for c in cells))

    payload = {
        "hn_pool": {"posts": len(y_hn), "weak_positives": int(y_hn.sum())},
        "logistic_regression": {"c": best_c, "cv_average_precision": cv_results},
        "thresholds_from_hn": {"icp_best_of_3": thr_icp, "logistic_regression": thr_lr},
        "gold_prevalence": prevalence,
        "ranking": reports,
        "operating_points": operating,
        "by_language": by_language,
    }
    OUT.write_text(json.dumps(rounded(payload), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT} (counts and metrics only, no post text).")
    return 0


if __name__ == "__main__":
    sys.exit(main())