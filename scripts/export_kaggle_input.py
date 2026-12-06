import json
from pathlib import Path

from signaldesk.gold import read_pool

POOL = Path("data/gold_pool.jsonl")
OUT = Path("data/kaggle/gold_posts.jsonl")


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pool = read_pool(POOL)
    with OUT.open("w", encoding="utf-8") as f:
        for r in pool:
            row = {k: r[k] for k in ("id", "company", "title", "description")}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(pool)} posts -> {OUT}")


if __name__ == "__main__":
    main()
