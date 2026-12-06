import argparse
import sys
from pathlib import Path

from signaldesk.gold import read_key
from signaldesk.gold_labels import (
    import_labels,
    read_labels_csv,
    read_sheet,
    summarize,
    write_labels,
)

KEY = Path("gold/gold_key.csv")
LABEL_FILE = Path("gold/labels.csv")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="data/gold_labeling.xlsx")
    parser.add_argument("--final", action="store_true", help="fail if any post is unlabelled")
    parser.add_argument("--force", action="store_true", help="allow fewer labels than before")
    args = parser.parse_args()

    result = import_labels(read_sheet(Path(args.path)), read_key(KEY))
    for warning in result.warnings:
        print(f"warning: {warning}")
    if result.errors:
        print(f"{len(result.errors)} problem(s) found. Nothing was written.\n")
        for error in result.errors[:30]:
            print(f"  {error}")
        return 1
    if args.final and result.unlabeled:
        print(f"{result.unlabeled} post(s) are still unlabelled. Nothing was written.")
        return 1
    existing = len(read_labels_csv(LABEL_FILE))
    if len(result.labels) < existing and not args.force:
        print(f"This workbook has {len(result.labels)} labels but {LABEL_FILE} has {existing}.")
        print("It looks like an older copy. Use --force if that is intended.")
        return 1

    write_labels(LABEL_FILE, result.labels)
    s = summarize(result.labels, read_key(KEY))
    print(f"{s['labeled']} of {result.total} labelled ({result.unlabeled} to go) -> {LABEL_FILE}")
    print(f"by label:   {s['by_label']}")
    print(f"by stratum: {s['by_stratum']}")
    print(f"positives:  strict={s['strict_positives']}  inclusive={s['inclusive_positives']}")
    print(
        "found among rule-unflagged posts: "
        f"strict={s['unflagged_strict_positives']}  "
        f"inclusive={s['unflagged_inclusive_positives']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())