import csv
import sys
from collections import Counter
from pathlib import Path

LABELS = ("strong", "maybe", "none", "vendor", "parse_error")
KEY = Path("data/hn_pool_key.csv")


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    preds = {r["job_id"]: r["label"] for r in read(Path(sys.argv[1]))}
    key = {r["job_id"]: r for r in read(KEY)}
    groups: dict[tuple[str, str], Counter] = {}
    for job_id, label in preds.items():
        info = key[job_id]
        flagged = "flagged by rules" if info["rule_flagged"] == "1" else "not flagged"
        groups.setdefault((flagged, info["stratum"]), Counter())[label] += 1
    print(f"{'group':<30}" + "".join(f"{name:>13}" for name in LABELS))
    for (flagged, stratum), counts in sorted(groups.items()):
        row = f"{flagged + ', ' + stratum:<30}"
        print(row + "".join(f"{counts.get(name, 0):>13}" for name in LABELS))


if __name__ == "__main__":
    main()
