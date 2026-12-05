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
    print(f"sync run {run.id}: {run.status}, sent={run.rows_out}, attempted={run.rows_in}")
    return 0 if run.status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())