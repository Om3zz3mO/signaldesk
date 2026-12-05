from collections import Counter

from signaldesk.ingest.arbeitnow import ArbeitnowIngester
from signaldesk.transform.signals import extract_signals


def main() -> None:
    counts: Counter[str] = Counter()
    total = 0
    for post in ArbeitnowIngester().fetch(max_pages=5):
        total += 1
        found = extract_signals(post.title, post.description)
        counts.update(s.type for s in found)
        for s in found:
            print(f"{post.company_name} | {s.type} | {s.evidence_text[:100]}")
    print(f"\n{total} posts scanned")
    for name, n in counts.most_common():
        print(f"  {name}: {n}")


if __name__ == "__main__":
    main()