import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from signaldesk.gold import select_sample, write_key, write_pool
from signaldesk.gold_workbook import build_workbook
from signaldesk.ingest.arbeitnow import ArbeitnowIngester
from signaldesk.transform.lang import guess_language
from signaldesk.transform.signals import extract_signals

POOL = Path("data/gold_pool.jsonl")
WORKBOOK = Path("data/gold_labeling.xlsx")
KEY = Path("gold/gold_key.csv")
SAMPLING = Path("gold/sampling.json")
LABEL_FILE = Path("gold/labels.csv")
RULES_VERSION = "v1"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=5)
    parser.add_argument("--target", type=int, default=400)
    parser.add_argument("--force", action="store_true", help="replace an existing pool")
    args = parser.parse_args()

    if POOL.exists() and not args.force:
        print(f"{POOL} already exists. Re-exporting would change which posts you label.")
        return 1
    if LABEL_FILE.exists() and LABEL_FILE.stat().st_size > 0:
        print(f"{LABEL_FILE} contains labels. Delete it by hand first to start over.")
        return 1

    records: dict[str, dict] = {}
    for post in ArbeitnowIngester().fetch(max_pages=args.pages):
        job_id = f"{post.source}:{post.external_id}"
        if job_id in records:
            continue
        signals = sorted({s.type for s in extract_signals(post.title, post.description)})
        records[job_id] = {
            "id": job_id,
            "company": post.company_name,
            "title": post.title,
            "location": post.location,
            "url": post.url,
            "description": post.description,
            "language": guess_language(f"{post.title} {post.description}"),
            "signals": signals,
            "flagged": bool(signals),
        }

    sample, stats = select_sample(list(records.values()), target=args.target)
    stats.update(
        rules_version=RULES_VERSION,
        source="arbeitnow",
        exported_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    write_pool(POOL, sample)
    write_key(KEY, sample)
    SAMPLING.parent.mkdir(parents=True, exist_ok=True)
    SAMPLING.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    build_workbook(sample, WORKBOOK)

    print(json.dumps(stats, indent=2))
    print(f"\nWorkbook: {WORKBOOK}  (raw text: stays in data/, never committed)")
    print(f"Sealed key: {KEY}  (don't open it until you've finished labelling)")
    return 0


if __name__ == "__main__":
    sys.exit(main())