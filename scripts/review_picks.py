import csv
import re
from collections import Counter
from pathlib import Path

import numpy as np

from signaldesk.gold import read_key, read_pool
from signaldesk.gold_labels import read_labels_csv
from signaldesk.ml_eval import hybrid_predictions

EMB = Path("data/embeddings_e5small_v1.npz")
POOL = Path("data/gold_pool.jsonl")
KEY = Path("gold/gold_key.csv")
LABELS = Path("gold/labels.csv")
QWEN = Path("data/predictions_qwen7b_v1.csv")
SECURITY_WORDS = re.compile(r"secur|compliance|risk|audit|privacy|governance|identity", re.I)


def main() -> None:
    key = read_key(KEY)
    labels = {r["job_id"]: r for r in read_labels_csv(LABELS)}
    pool = {r["id"]: r for r in read_pool(POOL)}
    qwen = {}
    if QWEN.exists():
        with QWEN.open(newline="", encoding="utf-8") as f:
            qwen = {r["job_id"]: r["label"] for r in csv.DictReader(f)}

    emb = np.load(EMB)
    gold_ids = [str(i) for i in emb["gold_ids"]]
    keep = [i for i, job in enumerate(gold_ids) if job in labels]
    ids = [gold_ids[i] for i in keep]
    icp = emb["gold_icp"][keep]
    names = [str(n) for n in emb["icp_names"]]
    flagged = [bool(key[j]["rule_flagged"]) for j in ids]
    _, tier2, threshold = hybrid_predictions(ids, flagged, icp.max(axis=1), 0.05)

    picks = sorted(
        (i for i, picked in enumerate(tier2) if picked), key=lambda i: -icp[i].max()
    )
    print(f"{len(picks)} tier-2 picks (similarity above {threshold:.3f}), highest first:\n")
    for i in picks:
        job_id, post = ids[i], pool[ids[i]]
        print(
            f"{icp[i].max():.3f} {names[int(icp[i].argmax())]:<22}"
            f"you={labels[job_id]['label']:<7}qwen={qwen.get(job_id, '-'):<7}"
            f"{post['company'][:22]:<23}| {post['title'][:55]} | {post['location'] or '-'}"
        )

    unflagged = [i for i, f in enumerate(flagged) if not f]
    in_title = [bool(SECURITY_WORDS.search(pool[ids[i]]["title"])) for i in unflagged]
    pick_title = [bool(SECURITY_WORDS.search(pool[ids[i]]["title"])) for i in picks]
    print(
        f"\nSecurity-sounding word in the title: {sum(pick_title)}/{len(picks)} of the picks, "
        f"{sum(in_title)}/{len(unflagged)} of all unflagged posts"
    )
    closest = Counter(names[int(icp[i].argmax())] for i in picks)
    print("Closest ICP description among picks:", dict(closest))
    print("Language among picks:", dict(Counter(labels[ids[i]]["language"] for i in picks)))


if __name__ == "__main__":
    main()
