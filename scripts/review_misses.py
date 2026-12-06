from pathlib import Path

from signaldesk.gold import read_key, read_pool
from signaldesk.gold_labels import read_labels_csv
from signaldesk.transform.normalize import normalize_name
from signaldesk.transform.score import VENDORS

POOL = Path("data/gold_pool.jsonl")
KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")


def main() -> None:
    labels = read_labels_csv(LABELS)
    key = read_key(KEY)
    pool = {r["id"]: r for r in read_pool(POOL)}

    print("MISSED BY THE RULES (labelled maybe or strong, but not flagged)\n")
    for row in labels:
        if key[row["job_id"]]["rule_flagged"] == 0 and row["label"] in ("maybe", "strong"):
            post = pool[row["job_id"]]
            print(f"- {post['company']} | {post['title']}")
            print(f"  standard: {row['standard'] or '-'}  notes: {row['notes'] or '-'}")

    print("\nVENDORS YOU LABELLED\n")
    vendors = sorted({pool[r["job_id"]]["company"] for r in labels if r["label"] == "vendor"})
    for name in vendors:
        flag = "" if normalize_name(name) in VENDORS else "   <- not in the VENDORS blocklist"
        print(f"- {name}{flag}")


if __name__ == "__main__":
    main()
