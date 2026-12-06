import csv
import sys
from pathlib import Path

from signaldesk.evidence import match_level
from signaldesk.gold import read_pool


def main() -> None:
    pool = {r["id"]: r for r in read_pool(Path("data/gold_pool.jsonl"))}
    with Path(sys.argv[1]).open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    counts = {"exact": 0, "close": 0, "missing": 0}
    problems = []
    for row in rows:
        post = pool.get(row["job_id"])
        if post is None:
            continue
        quote = row.get("evidence") or ""
        level, score = match_level(quote, f"{post['title']} {post['description']}")
        if level == "empty":
            continue
        counts[level] += 1
        if level != "exact":
            problems.append((level, score, post["company"], row["label"], quote))
    summary = " ".join(f"{name}={n}" for name, n in counts.items())
    print(f"{sum(counts.values())} quotes checked: {summary}")
    for level, score, company, label, quote in sorted(problems):
        print(f"\n[{level} {score}] {company} | model said {label}\n  {quote}")


if __name__ == "__main__":
    main()