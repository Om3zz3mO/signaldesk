import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from signaldesk.transform.score import SIGNAL_POINTS

DEFAULT_CS = (0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0)


def rule_post_score(signal_types: str | None) -> int:
    """Post-level rule score: the points of each distinct signal type found in the post."""
    types = [t for t in (signal_types or "").split(";") if t]
    return sum(SIGNAL_POINTS[t][0] for t in types if t in SIGNAL_POINTS)


def make_model(c: float):
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=c, class_weight="balanced", max_iter=5000),
    )


def cv_probabilities(x, y, c, seed=7, folds=5, repeats=3):
    """Out-of-fold probabilities, averaged over repeated stratified folds."""
    totals = np.zeros(len(y))
    for repeat in range(repeats):
        splitter = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed + repeat)
        for train, test in splitter.split(x, y):
            model = make_model(c).fit(x[train], y[train])
            totals[test] += model.predict_proba(x[test])[:, 1]
    return totals / repeats


def choose_c(x, y, cs=DEFAULT_CS, seed=7):
    """Pick the regularisation strength with the best cross-validated average precision.

    Ties go to the smaller C (stronger regularisation).
    """
    results = {}
    for c in cs:
        results[c] = float(average_precision_score(y, cv_probabilities(x, y, c, seed)))
    best = max(results, key=results.get)
    return best, results


def best_f1_threshold(y, scores) -> float:
    precision, recall, thresholds = precision_recall_curve(y, scores)
    denom = np.maximum(precision[:-1] + recall[:-1], 1e-12)
    f1 = 2 * precision[:-1] * recall[:-1] / denom
    return float(thresholds[int(np.argmax(f1))])


def weighted_auc_ap(y, scores, weights):
    y = np.asarray(y)
    if len(np.unique(y)) < 2:
        return None
    return (
        float(roc_auc_score(y, scores, sample_weight=weights)),
        float(average_precision_score(y, scores, sample_weight=weights)),
    )


def _interval(values):
    if not values:
        return None
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)


def bootstrap_auc_ap(y, scores, weights, strata, n_boot=1000, seed=7):
    """95% intervals for weighted AUC and AP, resampling within each sampling stratum."""
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(strata == s) for s in np.unique(strata)]
    aucs: list[float] = []
    aps: list[float] = []
    for _ in range(n_boot):
        idx = np.concatenate([rng.choice(g, size=len(g), replace=True) for g in groups])
        result = weighted_auc_ap(y[idx], scores[idx], weights[idx])
        if result:
            aucs.append(result[0])
            aps.append(result[1])
    return _interval(aucs), _interval(aps)


def score_report(y, scores, weights, strata, n_boot=1000):
    point = weighted_auc_ap(y, scores, weights)
    if point is None:
        return None
    auc_ci, ap_ci = bootstrap_auc_ap(y, scores, weights, strata, n_boot)
    return {
        "auc": point[0],
        "auc_ci": auc_ci,
        "ap": point[1],
        "ap_ci": ap_ci,
        "prevalence": float(np.sum(weights * y) / np.sum(weights)),
    }