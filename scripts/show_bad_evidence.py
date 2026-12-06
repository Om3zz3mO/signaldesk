import csv
import re
import sys
from pathlib import Path

from signaldesk.gold import read_pool


def norm(text) -> str:
    return re.sub(r"\s+", " ", text or "").strip().casefold().strip(" \"'.…")


def fragments(quote: str) -> list[str]:
    return [norm(p) for p in re.split(r"\.\.\.|…", quote) if norm(p)]


def main() -> None:
    pool = {r["id"]: r for r in read_pool(Path("data/gold_pool.jsonl"))}
    with Path(sys.argv[1]).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        quote = row.get("evidence") or ""
        post = pool.get(row["job_id"])
        if not norm(quote) or post is None:
            continue
        text = norm(f"{post['title']} {post['description']}")
        if not all(part in text for part in fragments(quote)):
            print(f"- {post['company']} | model said {row['label']}")
            print(f"  quote: {quote}\n")


if __name__ == "__main__":
    main()
