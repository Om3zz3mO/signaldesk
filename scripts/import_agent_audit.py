import argparse
import json
import sys
from pathlib import Path

from signaldesk.agent_audit import join_audit, read_audit_sheet, summarize_audit
from signaldesk.agent_cases_v3 import NEW_CASES
from signaldesk.agent_eval import CASES, STANDARD_NAMES, forbidden_terms_in
from signaldesk.evaluate import wilson

OUT = Path("docs/agent_audit_v2_result.json")


def share(k: int, n: int) -> str:
    if n == 0:
        return "n/a"
    low, high = wilson(k, n)
    return f"{k} of {n} ({100 * low:.0f}-{100 * high:.0f}%)"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="data/agent_audit_v2_completed.xlsx")
    parser.add_argument("--eval", default="docs/agent_eval_v2.json")
    parser.add_argument("--partial", action="store_true", help="analyse only the audited rows")
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()

    payload = json.loads(Path(args.eval).read_text(encoding="utf-8"))
    texts = payload["texts"]
    joined = join_audit(read_audit_sheet(Path(args.path)), texts)
    if joined.errors:
        print(f"{len(joined.errors)} problem(s) found:\n")
        print("\n".join(f"  {e}" for e in joined.errors[:30]))
        return 1
    if joined.unaudited and not args.partial:
        print(f"{len(joined.unaudited)} text(s) have an empty 'unsupported' cell:")
        print("  " + ", ".join(joined.unaudited))
        print("Enter 0 where everything is supported, or use --partial.")
        return 1
    if joined.missing_from_sheet:
        print(f"warning: {len(joined.missing_from_sheet)} evaluated text(s) are not in the sheet")

    records = joined.records
    summary = summarize_audit(records)
    print(f"prompt {payload['prompt_version']}, model {payload['model']}: ")
    print(f"{len(records)} texts audited ({len(joined.unaudited)} still empty)\n")
    for kind in ("note", "email"):
        b = summary[kind]
        print(
            f"{kind}: {b['texts']} texts, {b['with_unsupported']} with unsupported "
            f"statements, {b['unsupported_total']} statements in total"
        )
    for prefix, name in (("N", "fresh cases"), ("C", "original 16 (seen)")):
        for kind in ("note", "email"):
            rows = [r for r in records if r["item"].startswith(prefix) and r["kind"] == kind]
            if rows:
                bad = sum(r["unsupported"] > 0 for r in rows)
                print(f"{name} {kind}s: {share(bad, len(rows))} with unsupported statements")
    passed, flagged = summary["checker_passed"], summary["checker_flagged"]
    print(
        f"\nThe checker passed {passed['texts']} texts. Of those, "
        f"{share(passed['with_unsupported'], passed['texts'])} had at least one unsupported "
        f"statement ({passed['unsupported_total']} statements in total): that is what it lets "
        "through."
    )
    print(
        f"After the retry the checker still flagged {flagged['texts']} texts; "
        f"{flagged['with_unsupported']} of them had unsupported statements."
    )

    retried = [t for t in texts if not t.get("error") and t.get("calls", 1) > 1]
    print(f"\nTexts that needed a retry: {len(retried)}")
    for t in retried:
        print(f"  {t['item']} ({t['trap']}): {t['calls']} calls; {t['problems'] or 'passed'}")

    case_by_id = {c.id: c for c in CASES + NEW_CASES}
    before = after = 0
    still_flagged = []
    for t in texts:
        if t.get("error") or t.get("skipped"):
            continue
        before += bool(t["forbidden"])
        is_email = t["item"].endswith("-email")
        hits = forbidden_terms_in(
            t["text"],
            case_by_id[t["item"].split("-")[0]].forbidden,
            payload.get("offer") if is_email else None,
            ignore=STANDARD_NAMES if is_email else (),
        )
        if hits:
            after += 1
            still_flagged.append(f"{t['item']}: {hits}")
    print(f"\nForbidden wording, offer sentence excluded: {after} texts (was {before})")
    for line in still_flagged:
        print(f"  {line}")

    with_issues = sorted(
        (r for r in records if r["unsupported"] > 0), key=lambda r: (-r["unsupported"], r["item"])
    )
    print(f"\nTexts with unsupported statements: {len(with_issues)}")
    for r in with_issues:
        print(f"\n[{r['item']}] {r['unsupported']} unsupported | checker: {r['status']}")
        print(f"  case: {r['trap']}")
        print(f"  your notes: {r['notes'] or '-'}")
        print("  text: " + r["text"].replace("\n", "\n        "))

    result = {
        "prompt_version": payload["prompt_version"],
        "model": payload["model"],
        "audited": len(records),
        "unaudited": joined.unaudited,
        "summary": summary,
        "forbidden_wording_texts": {"before": before, "after_excluding_offer": after},
        "records": records,
        "caveats": [
            "One auditor, and the same person who wrote the prompts and the guide.",
            "Blind to the checker result, but not to the fact that a checker exists.",
            "16 synthetic cases, one model, one run.",
        ],
    }
    Path(args.out).write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"\nWrote {args.out} (synthetic texts only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())