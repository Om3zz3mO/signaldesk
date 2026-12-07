import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from signaldesk.agent import PROMPT_VERSION, offer_text
from signaldesk.agent_eval import CASES, build_audit_workbook, run_eval, summarize
from signaldesk.llm import LLMError, llm_from_env
from signaldesk.logging_config import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default=PROMPT_VERSION)
    parser.add_argument("--pause", type=float, default=2.5, help="seconds between texts")
    parser.add_argument("--only", help="comma-separated case ids, for example C01,C04")
    args = parser.parse_args()
    setup_logging()

    try:
        llm = llm_from_env()
    except LLMError as exc:
        print(exc)
        return 1
    wanted = set(args.only.split(",")) if args.only else None
    cases = [c for c in CASES if wanted is None or c.id in wanted]
    if not cases:
        print("No matching case ids.")
        return 1
    try:
        results = run_eval(llm, cases, pause=args.pause)
    except LLMError as exc:
        print(exc)
        return 1

    summary = summarize(results)
    print(f"prompt {PROMPT_VERSION}, {len(cases)} cases, model {getattr(llm, 'model', '-')}\n")
    for kind, s in summary.items():
        print(
            f"{kind}: {s['texts']} texts, {s['errors']} errors | first pass {s['first_pass']}, "
            f"retried {s['retried']}, still flagged {s['still_flagged']} | missing evidence "
            f"{s['missing_evidence']}, forbidden wording {s['forbidden_wording']} | "
            f"clean {s['clean']} | avg {s['avg_words']} words"
        )
    by_id = {c.id: c for c in cases}
    for r in results:
        if r.error or r.problems or r.missing or r.forbidden:
            print(f"\n{r.item} ({by_id[r.case_id].trap})")
            for label, values in (
                ("error", [r.error] if r.error else []),
                ("checker", r.problems),
                ("missing", r.missing),
                ("forbidden wording", r.forbidden),
            ):
                for value in values:
                    print(f"  {label}: {value}")

    out = Path("docs") / f"agent_eval_{args.label}.json"
    payload = {
        "label": args.label,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompt_version": PROMPT_VERSION,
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
            }
            for r in results
        ],
    }
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    workbook = Path("data") / f"agent_audit_{args.label}.xlsx"
    build_audit_workbook(results, cases, workbook)
    print(f"\nWrote {out} (synthetic data only) and {workbook}")
    return 0


if __name__ == "__main__":
    sys.exit(main())