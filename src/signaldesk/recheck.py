import random
from collections import Counter, defaultdict

LABELS = ("strong", "maybe", "none", "vendor")
POSITIVE = ("strong", "maybe")
QUOTAS = {"strong": 10, "maybe": 12, "none": 6, "vendor": 2}


def select_recheck(labels: list[dict], quotas: dict | None = None, seed: int = 11) -> list[str]:
    """Pick posts to relabel, weighted toward the strong/maybe boundary. Shuffled."""
    quotas = quotas or QUOTAS
    rng = random.Random(seed)
    groups = defaultdict(list)
    for row in labels:
        groups[row["label"]].append(row["job_id"])
    picked: list[str] = []
    for label in LABELS:
        ids = sorted(groups.get(label, []))
        picked += rng.sample(ids, min(len(ids), quotas.get(label, 0)))
    rng.shuffle(picked)
    return picked


def _standards(row: dict) -> set[str]:
    return {s.strip() for s in (row.get("standard") or "").split(";") if s.strip()}


def compare_labels(original: dict[str, dict], second: dict[str, dict]) -> dict:
    """Compare two rounds of labels by the same person. Inputs map job_id to a label row."""
    ids = sorted(set(original) & set(second))
    confusion: dict[str, Counter] = {}
    for job_id in ids:
        confusion.setdefault(original[job_id]["label"], Counter())[second[job_id]["label"]] += 1
    both = [
        j for j in ids
        if original[j]["label"] in POSITIVE and second[j]["label"] in POSITIVE
    ]
    return {
        "n": len(ids),
        "exact": sum(original[j]["label"] == second[j]["label"] for j in ids),
        "strict_same": sum(
            (original[j]["label"] == "strong") == (second[j]["label"] == "strong") for j in ids
        ),
        "inclusive_same": sum(
            (original[j]["label"] in POSITIVE) == (second[j]["label"] in POSITIVE) for j in ids
        ),
        "confusion": {label: dict(counts) for label, counts in confusion.items()},
        "standards_compared": len(both),
        "standards_same": sum(_standards(original[j]) == _standards(second[j]) for j in both),
    }