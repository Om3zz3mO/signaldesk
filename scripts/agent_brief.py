import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.agent import (
    EMAIL_SYSTEM,
    NARRATIVE_SYSTEM,
    AgentError,
    build_brief,
    facts_text,
    gather_facts,
    generate_for_top,
    ranked_accounts,
)
from signaldesk.db.models import Account
from signaldesk.db.session import make_engine
from signaldesk.llm import LLMError, llm_from_env
from signaldesk.logging_config import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=3, help="how many new briefs to create")
    parser.add_argument("--min-score", type=int, default=60)
    parser.add_argument("--account", help="part of a company name instead of the top scores")
    parser.add_argument("--dry-run", action="store_true", help="show the facts; call nothing")
    args = parser.parse_args()
    setup_logging()

    with Session(make_engine()) as session:
        if args.account:
            pattern = f"%{args.account.lower()}%"
            ids = list(
                session.scalars(
                    select(Account.id).where(Account.name_norm.like(pattern)).order_by(Account.id)
                )
            )[:5]
        else:
            ids = [i for i, _ in ranked_accounts(session, args.min_score)[: args.top]]
        if not ids:
            print("No matching accounts.")
            return 1

        if args.dry_run:
            for account_id in ids:
                facts = gather_facts(session, account_id)
                if facts:
                    print("=" * 80)
                    print(facts_text(facts))
            print("\nThe model would receive these facts plus these instructions.")
            print(
                    f"\nNote instructions:\n{NARRATIVE_SYSTEM}\n\n"
                    f"Email instructions:\n{EMAIL_SYSTEM}"
                )
            return 0

        try:
            llm = llm_from_env()
        except LLMError as exc:
            print(exc)
            return 1
        if args.account:
            for account_id in ids:
                try:
                    result = build_brief(session, llm, account_id)
                except (LLMError, AgentError) as exc:
                    print(f"account {account_id}: {exc}")
                    continue
                state = "new" if result.created else "already existed"
                print(f"account {account_id}: {state}, status {result.status}")
        else:
            summary = generate_for_top(session, llm, top=args.top, min_score=args.min_score)
            print(
                f"created {summary.created}, already had {summary.cached}, "
                f"failed {summary.failed}"
            )
    print("Review with: python scripts/agent_review.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())