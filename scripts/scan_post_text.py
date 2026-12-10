import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from signaldesk.hygiene import overlap, shingles

CORPORA = ("data/gold_pool.jsonl", "data/kaggle/hn_posts.jsonl", "data/kaggle/gold_posts.jsonl")
COMMIT = re.compile(r"^commit ([0-9a-f]{40})$")
ID = re.compile(r"\b(?:arbeitnow|hn):[\w-]+")


def load_corpus() -> set[str]:
    corpus: set[str] = set()
    used = []
    for name in CORPORA:
        path = Path(name)
        if not path.exists():
            continue
        used.append(name)
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                corpus |= shingles(f"{row.get('title', '')} {row.get('description', '')}")
    print("post files compared against:", ", ".join(used) or "none")
    return corpus


def main() -> int:
    corpus = load_corpus()
    if not corpus:
        print("No local post text found: run this where data/ exists (the Codespace).")
        return 1
    proc = subprocess.Popen(
        ["git", "log", "--all", "-p", "--no-color", "--format=commit %H"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    hits: Counter = Counter()
    first: dict = {}
    commit = path = ""
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip("\n")
        match = COMMIT.match(line)
        if match:
            commit = match.group(1)[:8]
            continue
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        if overlap(ID.sub(" ", line[1:]), corpus):
            hits[path] += 1
            first.setdefault(path, commit)
    proc.wait()
    if not hits:
        print("RESULT: no committed line repeats 8 consecutive words of a real post.")
        return 0
    print(f"{sum(hits.values())} added lines overlap real post text:")
    for path, count in hits.most_common():
        print(f"  {path or '(unknown file)'}: {count} lines, first in {first[path]}")
    print("RESULT: review these files.")
    return 1


if __name__ == "__main__":
    sys.exit(main())