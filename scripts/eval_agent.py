import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from signaldesk.agent import facts_text as facts_text_v2
from signaldesk.agent import offer_text
from signaldesk.agent_cases_v3 import NEW_CASES
from signaldesk.agent_eval import CASES, build_audit_workbook, run_eval, summarize
from signaldesk.agent_v3 import facts_text_v3
from signaldesk.llm import LLMError, llm_from_env
from signaldesk.logging_config import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=("v2", "v3"), default="v3")
    parser.add_argument("--set", dest="case_set", choices=("old", "new", "both"), default="both")
    parser.add_argument("--label", help="output name; defaults to the version")
    parser.add_argument("--pause", type=float, default=2.5, help="seconds between texts")
    parser.add_argument("--only", help="comma-separated case ids, for example C01,N04")
    parser.add_argument("--force", action="store_true", help="overwrite an existing result")
    args = parser.parse_args()

    label = args.label or args.version
    out = Path("docs") / f"agent_eval_{label}.json"
    if out.exists() and not args.force:
        print(f"{out} already exists and may belong to an audited run. Use --label or --force.")
        return 1
    setup_logging()
    try:
        llm = llm_from_env()
    except LLMError as exc:
        print(exc)
        return 1
    pools = {"old": CASES, "new": NEW_CASES, "both": CASES + NEW_CASES}
    wanted = set(args.only.split(",")) if args.only else None
    cases = [c for c in pools[args.case_set] if wanted is None or c.id in wanted]
    if not cases:
        print("No matching case ids.")
        return 1
    try:
        results = run_eval(llm, cases, pause=args.pause, version=args.version)
    except LLMError as exc:
        print(exc)
        return 1

    summary = summarize(results)
    print(
        f"{args.version}, {len(cases)} cases ({args.case_set}), "
        f"model {getattr(llm, 'model', '-')}\n"
    )
    for kind, s in summary.items():
        print(
            f"{kind}: {s['texts']} texts, {s['skipped']} skipped, {s['errors']} errors | "
            f"first pass {s['first_pass']}, retried {s['retried']}, still flagged "
            f"{s['still_flagged']} | missing evidence {s['missing_evidence']}, forbidden "
            f"wording {s['forbidden_wording']} | clean {s['clean']} | avg {s['avg_words']} words"
        )
    by_id = {c.id: c for c in cases}
    for r in results:
        if r.error or r.problems or r.missing or r.forbidden:
            print(f"\n{r.item} ({by_id[r.case_id].trap})")
            for name, values in (
                ("error", [r.error] if r.error else []),
                ("checker", r.problems),
                ("missing", r.missing),
                ("forbidden wording", r.forbidden),
            ):
                for value in values:
                    print(f"  {name}: {value}")

    payload = {
        "label": label,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompt_version": args.version,
        "case_set": args.case_set,
        "model": getattr(llm, "model", "-"),
        "offer": offer_text(),
        "summary": summary,
        "texts": [
            {
                "item": r.item,
                "trap": by_id[r.case_id].trap,
                "text": r.text,
                "problems": r.problems,
                "calls": r.calls,
                "missing": r.missing,
                "forbidden": r.forbidden,
                "words": r.words,
                "error": r.error,
                "skipped": r.skipped,
            }
            for r in results
        ],
    }
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    workbook = Path("data") / f"agent_audit_{label}.xlsx"
    facts_fn = facts_text_v3 if args.version == "v3" else facts_text_v2
    build_audit_workbook(results, cases, workbook, facts_fn=facts_fn)
    print(f"\nWrote {out} (synthetic data only) and {workbook}")
    return 0


if __name__ == "__main__":
    sys.exit(main())