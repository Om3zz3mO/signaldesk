from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class AccountRecord:
    """What we send to a CRM for one account."""

    signaldesk_id: str
    name: str
    domain: str | None
    country: str | None
    score: int
    reasons: str
    rules_version: str


@dataclass(frozen=True)
class UpsertOutcome:
    signaldesk_id: str
    crm_id: str | None
    ok: bool
    error: str | None = None


@dataclass(frozen=True)
class OpportunityChange:
    opportunity_id: str
    crm_account_id: str | None
    stage: str
    changed_at: datetime


class CRMClient(ABC):
    name: str

    @abstractmethod
    def upsert_accounts(self, records: list[AccountRecord]) -> list[UpsertOutcome]:
        """Create or update accounts, keyed by signaldesk_id. Must be idempotent."""

    @abstractmethod
    def create_note(self, crm_account_id: str, text: str) -> str:
        """Attach a note to an account. Returns the note's id in the CRM."""

    @abstractmethod
    def get_changed_opportunities(self, since: datetime) -> list[OpportunityChange]:
        """Opportunities whose stage changed after `since`."""