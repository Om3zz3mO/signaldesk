import argparse
import sys

from sqlalchemy.orm import Session

from signaldesk.agent import AgentError, approve_brief, pending_briefs, reject_brief
from signaldesk.crm.salesforce import SalesforceClient
from signaldesk.db.models import Account
from signaldesk.db.session import make_engine


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="show pending briefs, change nothing")
    args = parser.parse_args()
    crm = None
    with Session(make_engine()) as session:
        pending = pending_briefs(session)
        if not pending:
            print("Nothing to review.")
            return 0
        for brief in pending:
            account = session.get(Account, brief.account_id)
            p = brief.payload
            print("\n" + "=" * 80)
            print(f"[{brief.id}] {account.name} | status: {p['status']} | model: {p['llm']}")
            for problem in p.get("problems", []):
                print(f"  PROBLEM: {problem}")
            print(f"\n{p['narrative']}\n\n{p['email']}")
            if args.list:
                continue
            choice = input("\n[a]pprove / [r]eject / [s]kip / [q]uit: ").strip().lower()
            if choice == "q":
                break
            if choice == "r":
                reject_brief(session, brief.id)
                print("Rejected.")
            elif choice == "a":
                flagged = p["status"] != "ready"
                if flagged and input("Flagged. Type 'yes' to approve anyway: ") != "yes":
                    print("Skipped.")
                    continue
                crm = crm or SalesforceClient.from_env()
                try:
                    result = approve_brief(session, crm, brief.id, allow_flagged=flagged)
                except AgentError as exc:
                    print(f"Not approved: {exc}")
                    continue
                print(f"Note {result.note_id} written to Salesforce. The email was NOT sent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())