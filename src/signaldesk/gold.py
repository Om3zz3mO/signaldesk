import csv
import json
import random
from pathlib import Path

KEY_FIELDS = ["job_id", "rule_flagged", "stratum", "signal_types"]


def select_sample(records: list[dict], target: int = 300, flagged_cap: int = 100, seed: int = 42):
    """Stratified sample: every flagged post (up to the cap), the rest random unflagged.

    The flagged group measures precision. The unflagged group finds what the rules missed.
    Returns (shuffled sample with a 'stratum' field, stats needed to weight results later).
    """
    rng = random.Random(seed)
    flagged = [r for r in records if r["flagged"]]
    unflagged = [r for r in records if not r["flagged"]]
    picked_flagged = rng.sample(flagged, min(len(flagged), flagged_cap))
    n_unflagged = min(len(unflagged), max(0, target - len(picked_flagged)))
    picked_unflagged = rng.sample(unflagged, n_unflagged)
    sample = [
        {**r, "stratum": "flagged" if r["flagged"] else "unflagged"}
        for r in picked_flagged + picked_unflagged
    ]
    rng.shuffle(sample)
    stats = {
        "total_posts": len(records),
        "flagged_total": len(flagged),
        "unflagged_total": len(unflagged),
        "sampled_flagged": len(picked_flagged),
        "sampled_unflagged": len(picked_unflagged),
        "target": target,
        "flagged_cap": flagged_cap,
        "seed": seed,
    }
    return sample, stats


def weights_from_sampling(stats: dict) -> dict[str, float]:
    """How many posts in the full snapshot each labelled post stands for, per stratum.

    Population-level recall must use these weights: one positive found among the
    unflagged posts represents many unlabelled positives.
    """
    weights = {}
    for stratum in ("flagged", "unflagged"):
        total, sampled = stats[f"{stratum}_total"], stats[f"sampled_{stratum}"]
        weights[stratum] = total / sampled if sampled else 0.0
    return weights


def write_pool(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_pool(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_key(path: Path, records: list[dict]) -> None:
    """The sealed key: which posts the rules flagged. Never shown in the labelling workbook."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=KEY_FIELDS)
        writer.writeheader()
        for record in sorted(records, key=lambda r: r["id"]):
            writer.writerow(
                {
                    "job_id": record["id"],
                    "rule_flagged": int(record["flagged"]),
                    "stratum": record["stratum"],
                    "signal_types": ";".join(record.get("signals", [])),
                }
            )


def read_key(path: Path) -> dict[str, dict]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["rule_flagged"] = int(row["rule_flagged"])
    return {row["job_id"]: row for row in rows}