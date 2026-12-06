import argparse
import csv
import json
import sys
from pathlib import Path

from signaldesk.evaluate import wilson
from signaldesk.gold import read_pool
from signaldesk.gold_labels import check_row, read_labels_csv, read_sheet
from signaldesk.recheck import LABELS, compare_labels

IDS = Path("gold/recheck_ids.csv")
LABEL_FILE = Path("gold/labels.csv")
POOL = Path("data/gold_pool.jsonl")
MODEL = Path("data/predictions_qwen7b_v1.csv")
OUT = Path("gold/recheck_result.json")


def pct_ci(k: int, n: int) -> str:
    if n == 0:
        return "n/a"
    low, high = wilson(k, n)
    return f"{100 * k / n:.0f}% ({100 * low:.0f}-{100 * high:.0f}%)"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="data/gold_recheck.xlsx")
    parser.add_argument("--partial", action="store_true", help="analyse only the labelled rows")
    args = parser.parse_args()

    with IDS.open(newline="", encoding="utf-8") as f:
        expected = {r["job_id"] for r in csv.DictReader(f)}
    original = {r["job_id"]: r for r in read_labels_csv(LABEL_FILE)}

    second: dict[str, dict] = {}
    seen: set[str] = set()
    errors: list[str] = []
    unlabeled = 0
    for row in read_sheet(Path(args.path)):
        job_id = str(row.get("job_id") or "").strip()
        where = f"row {row['_row']} ({job_id or 'no job_id'})"
        if job_id not in expected:
            errors.append(f"{where}: not part of the recheck sample")
            continue
        if job_id in seen:
            errors.append(f"{where}: duplicate job_id")
            continue
        seen.add(job_id)
        clean, problems = check_row({**row, "job_id": job_id})
        if problems:
            errors.extend(f"{where}: {p}" for p in problems)
        elif clean is None:
            unlabeled += 1
        else:
            second[job_id] = clean
    if errors:
        print(f"{len(errors)} problem(s) found:\n")
        print("\n".join(f"  {e}" for e in errors[:30]))
        return 1
    if unlabeled and not args.partial:
        print(f"{unlabeled} post(s) are still unlabelled. Use --partial to look at the rest.")
        return 1
    if expected - seen:
        print(f"warning: {len(expected - seen)} sampled posts are missing from the sheet")

    result = compare_labels({j: original[j] for j in second}, second)
    n = result["n"]
    print(f"{n} posts relabelled ({unlabeled} still to do)\n")
    print("Where your first label went the second time:")
    for label in LABELS:
        counts = result["confusion"].get(label)
        if not counts:
            continue
        total = sum(counts.values())
        moved = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()) if k != label)
        print(
            f"  first {label:<7}{total:>3} posts: again {label}: "
            f"{pct_ci(counts.get(label, 0), total)}; moved to: {moved or '-'}"
        )
    print("\nOverall (this sample is weighted toward the hard cases, so it reads low):")
    print(f"  exact label agreement:   {pct_ci(result['exact'], n)}")
    print(f"  strict (strong only):    {pct_ci(result['strict_same'], n)}")
    print(f"  inclusive (strong+maybe): {pct_ci(result['inclusive_same'], n)}")
    print(
        f"  same standards on posts positive both times: "
        f"{pct_ci(result['standards_same'], result['standards_compared'])}"
    )

    if MODEL.exists():
        with MODEL.open(newline="", encoding="utf-8") as f:
            model = {r["job_id"]: r["label"] for r in csv.DictReader(f)}
        ids = sorted(second)

        first_vs_model = sum(original[j]["label"] == model[j] for j in ids)
        second_vs_model = sum(second[j]["label"] == model[j] for j in ids)
        print("\nSame posts, Qwen 7B versus you:")
        print(f"  model vs your first label:  {pct_ci(first_vs_model, len(ids))}")
        print(f"  model vs your second label: {pct_ci(second_vs_model, len(ids))}")
        maybes = [j for j in ids if original[j]["label"] == "maybe"]
        if maybes:
            you = sum(second[j]["label"] == "strong" for j in maybes)
            qwen = sum(model[j] == "strong" for j in maybes)
            print(
                f"  of your {len(maybes)} first-round maybes: you said strong {you} times on the "
                f"second pass, the model said strong {qwen} times"
            )

    if result["n"]:
        pool = {r["id"]: r for r in read_pool(POOL)}
        changed = [j for j in sorted(second) if original[j]["label"] != second[j]["label"]]
        if changed:
            print("\nPosts where your label changed:")
        for j in changed:
            post = pool[j]
            print(
                f"  {post['company']} | {post['title'][:60]}: "
                f"{original[j]['label']} -> {second[j]['label']}"
            )

    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT} (counts only, no post text).")
    return 0


if __name__ == "__main__":
    sys.exit(main())