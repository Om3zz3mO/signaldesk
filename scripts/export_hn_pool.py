import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from signaldesk.gold import read_pool
from signaldesk.hn_pool import dedupe_latest, drop_gold_companies, select_pool
from signaldesk.ingest.hn import HNIngester
from signaldesk.transform.signals import extract_signals

GOLD_POOL = Path("data/gold_pool.jsonl")
OUT = Path("data/kaggle/hn_posts.jsonl")
KEY = Path("data/hn_pool_key.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=12)
    args = parser.parse_args()
    if not GOLD_POOL.exists():
        print(f"{GOLD_POOL} not found: the leak guard needs the gold set's company names.")
        return 1

    gold_companies = [r["company"] for r in read_pool(GOLD_POOL)]
    fetched = list(HNIngester(require_company=False).fetch(months=args.months))
    unique = dedupe_latest(fetched)
    kept, dropped = drop_gold_companies(unique, gold_companies)
    selected = select_pool(kept)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f, KEY.open("w", newline="", encoding="utf-8") as k:
        key = csv.writer(k)
        key.writerow(["job_id", "stratum", "rule_flagged", "signal_types"])
        for post, stratum in selected:
            job_id = f"hn:{post.external_id}"
            types = sorted({s.type for s in extract_signals(post.title, post.description)})
            row = {
                "id": job_id,
                "company": post.company_name or "(unknown)",
                "title": post.title,
                "description": post.description,
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            key.writerow([job_id, stratum, int(bool(types)), ";".join(types)])

    strata = Counter(s for _, s in selected)
    flagged = sum(1 for p, _ in selected if extract_signals(p.title, p.description))
    unknown = sum(1 for p, _ in selected if not p.company_name)
    print(f"fetched {len(fetched)} top-level posts from {args.months} threads")
    print(f"after repost dedupe: {len(unique)}")
    print(f"dropped for gold-set company overlap: {len(dropped)}")
    print(f"selected {len(selected)}: broad={strata['broad']} random={strata['random']}")
    print(f"already flagged by the rules: {flagged}; company unknown: {unknown}")
    print(f"\nWrote {OUT} and {KEY} (raw text stays in data/, never committed).")
    return 0


if __name__ == "__main__":
    sys.exit(main())