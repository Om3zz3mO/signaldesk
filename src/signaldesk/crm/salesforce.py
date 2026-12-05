import logging
import os
import re
import time
from datetime import UTC, datetime

import httpx
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from signaldesk.crm.base import AccountRecord, CRMClient, OpportunityChange, UpsertOutcome

log = logging.getLogger(__name__)

API_VERSION = "v62.0"
EXTERNAL_ID_FIELD = "SignalDesk_Id__c"
MAX_COLLECTION = 200  # Salesforce limit for one collections call


class SalesforceError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class SalesforceAuthError(SalesforceError):
    pass


class SalesforceLimitError(SalesforceError):
    pass


class _Retryable(Exception):
    pass


def _parse_dt(value: str) -> datetime:
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"unrecognised Salesforce datetime: {value!r}")


def _stamp(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class SalesforceClient(CRMClient):
    name = "salesforce"

    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        http: httpx.Client | None = None,
        sleep=time.sleep,
        api_version: str = API_VERSION,
        max_attempts: int = 4,
        usage_stop: float = 0.9,
    ):
        base = base_url.strip().rstrip("/")
        self._base = base if base.startswith("http") else f"https://{base}"
        self._api_base = self._base
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._http = http or httpx.Client(timeout=30)
        self._sleep = sleep
        self._version = api_version
        self._max_attempts = max_attempts
        self._usage_stop = usage_stop
        self._token: str | None = None
        self.api_used: int | None = None
        self.api_limit: int | None = None

    @classmethod
    def from_env(cls, **kwargs) -> "SalesforceClient":
        values = {}
        for key in ("SF_INSTANCE_URL", "SF_CLIENT_ID", "SF_CLIENT_SECRET"):
            if not os.environ.get(key):
                raise SalesforceError(f"missing environment variable {key}")
            values[key] = os.environ[key]
        return cls(
            values["SF_INSTANCE_URL"], values["SF_CLIENT_ID"], values["SF_CLIENT_SECRET"], **kwargs
        )

    # ---- plumbing -------------------------------------------------------------------------

    def _authenticate(self) -> None:
        try:
            resp = self._http.post(
                f"{self._base}/services/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
        except httpx.TransportError as exc:
            raise _Retryable(type(exc).__name__) from None
        if resp.status_code >= 500:
            raise _Retryable(f"token endpoint HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code != 200 or "access_token" not in body:
            detail = f"{body.get('error', '')} {body.get('error_description', '')}".strip()
            raise SalesforceAuthError(
                f"authentication failed: HTTP {resp.status_code} {detail}".strip(), resp.status_code
            )
        self._token = body["access_token"]
        self._api_base = body.get("instance_url", self._base).rstrip("/")

    def _note_usage(self, resp: httpx.Response) -> None:
        match = re.search(r"api-usage=(\d+)/(\d+)", resp.headers.get("Sforce-Limit-Info", ""))
        if match:
            self.api_used, self.api_limit = int(match[1]), int(match[2])

    def _check_budget(self) -> None:
        if self.api_used and self.api_limit and self.api_used / self.api_limit >= self._usage_stop:
            raise SalesforceLimitError(
                f"stopping at {self.api_used}/{self.api_limit} daily API calls"
            )

    def _attempt(self, method: str, path: str, **kwargs) -> httpx.Response:
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential_jitter(initial=1, max=20),
            retry=retry_if_exception_type(_Retryable),
            sleep=self._sleep,
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                if self._token is None:
                    self._authenticate()
                url = path if path.startswith("http") else f"{self._api_base}{path}"
                try:
                    resp = self._http.request(
                        method, url, headers={"Authorization": f"Bearer {self._token}"}, **kwargs
                    )
                except httpx.TransportError as exc:
                    raise _Retryable(type(exc).__name__) from None
                self._note_usage(resp)
                if resp.status_code == 429 or resp.status_code >= 500:
                    log.warning("salesforce HTTP %s, will retry", resp.status_code)
                    raise _Retryable(f"HTTP {resp.status_code}")
                return resp

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        self._check_budget()
        refreshed = False
        try:
            while True:
                resp = self._attempt(method, path, **kwargs)
                if resp.status_code == 401 and not refreshed:
                    log.info("salesforce token rejected; re-authenticating")
                    self._token, refreshed = None, True
                    continue
                break
        except _Retryable as exc:
            raise SalesforceError(f"salesforce unavailable after retries: {exc}") from None
        if resp.status_code >= 400:
            self._raise_for_error(resp)
        return resp

    @staticmethod
    def _raise_for_error(resp: httpx.Response) -> None:
        code, message = "", resp.text[:300]
        try:
            body = resp.json()
        except ValueError:
            body = None
        if isinstance(body, list) and body and isinstance(body[0], dict):
            code = body[0].get("errorCode", "")
            message = body[0].get("message", message)
        if code == "REQUEST_LIMIT_EXCEEDED":
            raise SalesforceLimitError(f"{code}: {message}", resp.status_code)
        raise SalesforceError(f"HTTP {resp.status_code} {code}: {message}", resp.status_code)

    # ---- CRMClient ------------------------------------------------------------------------

    @staticmethod
    def _account_payload(rec: AccountRecord) -> dict:
        payload = {
            "attributes": {"type": "Account"},
            EXTERNAL_ID_FIELD: rec.signaldesk_id,
            "Name": rec.name[:255],
            "SignalDesk_Score__c": rec.score,
            "SignalDesk_Reasons__c": rec.reasons,
            "SignalDesk_Updated__c": _stamp(datetime.now(UTC)),
        }
        if rec.domain:
            payload["Website"] = rec.domain
        return payload

    def upsert_accounts(self, records: list[AccountRecord]) -> list[UpsertOutcome]:
        path = f"/services/data/{self._version}/composite/sobjects/Account/{EXTERNAL_ID_FIELD}"
        outcomes: list[UpsertOutcome] = []
        for start in range(0, len(records), MAX_COLLECTION):
            chunk = records[start : start + MAX_COLLECTION]
            body = {"allOrNone": False, "records": [self._account_payload(r) for r in chunk]}
            results = self._send("PATCH", path, json=body).json()
            if not isinstance(results, list) or len(results) != len(chunk):
                raise SalesforceError("unexpected response from the upsert endpoint")
            for rec, res in zip(chunk, results, strict=True):
                if res.get("success"):
                    outcomes.append(UpsertOutcome(rec.signaldesk_id, res.get("id"), True))
                else:
                    errors = "; ".join(
                        f"{e.get('statusCode')}: {e.get('message')}" for e in res.get("errors", [])
                    )
                    outcomes.append(
                        UpsertOutcome(rec.signaldesk_id, None, False, errors or "unknown error")
                    )
        return outcomes

    def create_note(self, crm_account_id: str, text: str) -> str:
        resp = self._send(
            "POST",
            f"/services/data/{self._version}/sobjects/Task",
            json={
                "WhatId": crm_account_id,
                "Subject": "SignalDesk note",
                "Description": text[:32000],
                "Status": "Completed",
            },
        )
        return resp.json()["id"]

    def get_changed_opportunities(self, since: datetime) -> list[OpportunityChange]:
        soql = (
            "SELECT Id, AccountId, StageName, LastStageChangeDate, CreatedDate "
            "FROM Opportunity "
            f"WHERE SystemModstamp > {_stamp(since)} ORDER BY SystemModstamp ASC"
        )
        resp = self._send("GET", f"/services/data/{self._version}/query", params={"q": soql})
        changes: list[OpportunityChange] = []
        while True:
            data = resp.json()
            for row in data.get("records", []):
                stamp = row.get("LastStageChangeDate") or row["CreatedDate"]
                changes.append(
                    OpportunityChange(
                        row["Id"],
                        row.get("AccountId"),
                        row["StageName"],
                        _parse_dt(stamp),
                    )
                )
            if data.get("done", True) or not data.get("nextRecordsUrl"):
                return changes
            resp = self._send("GET", data["nextRecordsUrl"])