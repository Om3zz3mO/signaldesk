import csv
import re
import sys
from pathlib import Path

from signaldesk.gold import read_pool


def norm(text) -> str:
    return re.sub(r"\s+", " ", text or "").strip().casefold().strip(" \"'.…")


def main() -> None:
    pool = {
        r["id"]: norm(f"{r['title']} {r['description']}")
        for r in read_pool(Path("data/gold_pool.jsonl"))
    }
    with Path(sys.argv[1]).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    checked = found = 0
    for row in rows:
        quote = norm(row.get("evidence"))
        if not quote:
            continue
        checked += 1
        found += quote in pool.get(row["job_id"], "")
    print(f"{found}/{checked} evidence quotes appear verbatim in the post")
    print("(a quote the model shortened with '...' counts as not found, so treat this as a floor)")


if __name__ == "__main__":
    main()
