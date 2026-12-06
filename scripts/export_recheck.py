import argparse
import csv
import sys
from pathlib import Path

from signaldesk.gold import read_pool
from signaldesk.gold_labels import read_labels_csv
from signaldesk.gold_workbook import build_workbook
from signaldesk.recheck import select_recheck

POOL = Path("data/gold_pool.jsonl")
LABEL_FILE = Path("gold/labels.csv")
WORKBOOK = Path("data/gold_recheck.xlsx")
IDS = Path("gold/recheck_ids.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="replace an existing workbook")
    args = parser.parse_args()
    if WORKBOOK.exists() and not args.force:
        print(f"{WORKBOOK} already exists. Replacing it would erase any labels you entered.")
        return 1

    labels = read_labels_csv(LABEL_FILE)
    ids = select_recheck(labels)
    pool = {r["id"]: r for r in read_pool(POOL)}
    build_workbook([pool[j] for j in ids], WORKBOOK)

    IDS.parent.mkdir(parents=True, exist_ok=True)
    with IDS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["job_id"])
        writer.writerows([j] for j in sorted(ids))
    print(f"{len(ids)} posts -> {WORKBOOK}")
    print("Label them blind: do not open gold/labels.csv until you have imported the result.")
    return 0


if __name__ == "__main__":
    sys.exit(main())