import re
import subprocess
import sys
from collections import Counter

from signaldesk.hygiene import is_risky_path, scan_line

COMMIT = re.compile(r"^commit ([0-9a-f]{40})$")
MAX_SHOWN = 40


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], capture_output=True, check=True)
    return out.stdout.decode("utf-8", errors="replace")


def main() -> int:
    emails = sorted(set(git("log", "--all", "--format=%ae%n%ce").split()))
    names = git("log", "--all", "--diff-filter=AM", "--name-only", "--format=").splitlines()
    risky = [(p, why) for p in sorted({n for n in names if n}) if (why := is_risky_path(p))]

    findings: Counter = Counter()
    first_seen: dict = {}
    notebook_outputs: set = set()
    proc = subprocess.Popen(
        ["git", "log", "--all", "-p", "--no-color", "--format=commit %H"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    commit, path, commits = "", "", 0
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip("\n")
        match = COMMIT.match(line)
        if match:
            commit, commits = match.group(1)[:8], commits + 1
            continue
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        added = line[1:]
        if path.endswith(".ipynb") and '"output_type"' in added:
            notebook_outputs.add((path, commit))
        for rule, shown in scan_line(added):
            key = (rule.severity, rule.name, path)
            findings[key] += 1
            first_seen.setdefault(key, (commit, shown))
    proc.wait()

    print(f"{commits} commits scanned.")
    print(f"Author and committer emails in history: {', '.join(emails) or 'none'}\n")
    print(f"Files that should not be in git: {len(risky)}")
    for p, why in risky:
        print(f"  {p}: {why}")
    print(f"\nNotebook output blocks committed: {len(notebook_outputs)}")
    for p, c in sorted(notebook_outputs):
        print(f"  {p} (first seen in {c})")

    ordered = sorted(findings, key=lambda k: (k[0] != "high", k[1], k[2]))
    print(f"\nPattern findings: {len(ordered)} (file, rule) pairs")
    for key in ordered[:MAX_SHOWN]:
        severity, name, where = key
        c, shown = first_seen[key]
        print(f"  [{severity}] {name} | {where} | first in {c} | {shown} | x{findings[key]}")
    if len(ordered) > MAX_SHOWN:
        print(f"  ... and {len(ordered) - MAX_SHOWN} more")

    high = [k for k in findings if k[0] == "high"]
    bad = bool(high or risky or notebook_outputs)
    print("\nRESULT: " + ("NOT CLEAN: see above" if bad else "no high-severity findings"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())