import sys

from sqlalchemy.orm import Session

from signaldesk.crm.salesforce import SalesforceClient
from signaldesk.crm.sync import sync_accounts
from signaldesk.db.session import make_engine
from signaldesk.logging_config import setup_logging


def main() -> int:
    setup_logging()
    with Session(make_engine()) as session:
        run = sync_accounts(session, SalesforceClient.from_env())
        run_id, status, sent, attempted = run.id, run.status, run.rows_out, run.rows_in
    print(f"sync run {run_id}: {status}, sent={sent}, attempted={attempted}")
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())