from dataclasses import asdict
from datetime import datetime

from signaldesk.crm.base import AccountRecord, CRMClient, OpportunityChange, UpsertOutcome


class FakeCRM(CRMClient):
    """In-memory CRM for tests and local runs. Can simulate rejections and outages."""

    name = "fake"

    def __init__(self, fail_ids=(), raise_on_call: bool = False):
        self.accounts: dict[str, dict] = {}
        self.notes: list[tuple[str, str]] = []
        self.changes: list[OpportunityChange] = []
        self.fail_ids = set(fail_ids)
        self.raise_on_call = raise_on_call
        self.calls = 0

    def upsert_accounts(self, records: list[AccountRecord]) -> list[UpsertOutcome]:
        self.calls += 1
        if self.raise_on_call:
            raise ConnectionError("CRM unavailable")
        outcomes = []
        for rec in records:
            if rec.signaldesk_id in self.fail_ids:
                outcomes.append(
                    UpsertOutcome(rec.signaldesk_id, None, False, "rejected by fake CRM")
                )
                continue
            existing = self.accounts.get(rec.signaldesk_id)
            crm_id = existing["crm_id"] if existing else f"FAKE{len(self.accounts) + 1:05d}"
            self.accounts[rec.signaldesk_id] = {**asdict(rec), "crm_id": crm_id}
            outcomes.append(UpsertOutcome(rec.signaldesk_id, crm_id, True))
        return outcomes

    def create_note(self, crm_account_id: str, text: str) -> str:
        self.notes.append((crm_account_id, text))
        return f"NOTE{len(self.notes):05d}"

    def get_changed_opportunities(self, since: datetime) -> list[OpportunityChange]:
        return [c for c in self.changes if c.changed_at > since]