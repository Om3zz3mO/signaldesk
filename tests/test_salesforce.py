import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from signaldesk.crm.base import AccountRecord
from signaldesk.crm.salesforce import (
    SalesforceAuthError,
    SalesforceClient,
    SalesforceError,
    SalesforceLimitError,
)

BASE = "https://example.my.salesforce.com"
TOKEN_URL = f"{BASE}/services/oauth2/token"
UPSERT_URL = f"{BASE}/services/data/v62.0/composite/sobjects/Account/SignalDesk_Id__c"
QUERY_URL = f"{BASE}/services/data/v62.0/query"
TASK_URL = f"{BASE}/services/data/v62.0/sobjects/Task"

REC = AccountRecord("id-1", "Acme", "acme.com", "DE", 80, "mentions TISAX", "v1")
OK = [{"id": "001A", "success": True, "errors": []}]


def token(value="tok1"):
    return httpx.Response(200, json={"access_token": value, "instance_url": BASE})


def client(**kwargs):
    return SalesforceClient(BASE, "cid", "csecret", sleep=lambda s: None, **kwargs)


@respx.mock
def test_token_is_fetched_once_and_reused():
    auth = respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(return_value=httpx.Response(200, json=OK))
    sf = client()
    sf.upsert_accounts([REC])
    sf.upsert_accounts([REC])
    assert auth.call_count == 1
    assert route.call_count == 2


@respx.mock
def test_upsert_payload_and_auth_header():
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(return_value=httpx.Response(200, json=OK))
    client().upsert_accounts([REC])
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer tok1"
    sent = json.loads(request.content)
    assert sent["allOrNone"] is False
    rec = sent["records"][0]
    assert rec["attributes"] == {"type": "Account"}
    assert rec["SignalDesk_Id__c"] == "id-1"
    assert (rec["Name"], rec["Website"]) == ("Acme", "acme.com")
    assert rec["SignalDesk_Score__c"] == 80
    assert rec["SignalDesk_Reasons__c"] == "mentions TISAX"
    assert "SignalDesk_Updated__c" in rec


@respx.mock
def test_website_is_omitted_when_there_is_no_domain():
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(return_value=httpx.Response(200, json=OK))
    client().upsert_accounts([AccountRecord("id-2", "Bob", None, None, 10, "x", "v1")])
    assert "Website" not in json.loads(route.calls.last.request.content)["records"][0]


@respx.mock
def test_upsert_maps_success_and_per_record_errors():
    respx.post(TOKEN_URL).mock(return_value=token())
    results = [
        {"id": "001A", "success": True, "errors": []},
        {"success": False, "errors": [{"statusCode": "INVALID_FIELD", "message": "bad"}]},
    ]
    respx.patch(UPSERT_URL).mock(return_value=httpx.Response(200, json=results))
    other = AccountRecord("id-2", "Bob", None, None, 10, "x", "v1")
    good, bad = client().upsert_accounts([REC, other])
    assert (good.ok, good.crm_id) == (True, "001A")
    assert bad.ok is False
    assert "INVALID_FIELD: bad" in bad.error


@respx.mock
def test_reauthenticates_after_401():
    auth = respx.post(TOKEN_URL).mock(side_effect=[token("old"), token("new")])
    expired = httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID", "message": "expired"}])
    route = respx.patch(UPSERT_URL).mock(side_effect=[expired, httpx.Response(200, json=OK)])
    assert client().upsert_accounts([REC])[0].ok
    assert auth.call_count == 2
    assert route.calls.last.request.headers["authorization"] == "Bearer new"


@respx.mock
def test_retries_5xx_then_succeeds():
    auth = respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=OK)]
    )
    assert client().upsert_accounts([REC])[0].ok
    assert route.call_count == 2
    assert auth.call_count == 1


@respx.mock
def test_gives_up_after_max_attempts():
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(return_value=httpx.Response(503))
    with pytest.raises(SalesforceError, match="unavailable"):
        client(max_attempts=3).upsert_accounts([REC])
    assert route.call_count == 3


@respx.mock
def test_request_limit_error_is_fatal_and_not_retried():
    respx.post(TOKEN_URL).mock(return_value=token())
    limit = [{"errorCode": "REQUEST_LIMIT_EXCEEDED", "message": "limit reached"}]
    route = respx.patch(UPSERT_URL).mock(return_value=httpx.Response(403, json=limit))
    with pytest.raises(SalesforceLimitError):
        client().upsert_accounts([REC])
    assert route.call_count == 1


@respx.mock
def test_stops_before_exhausting_the_daily_budget():
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.patch(UPSERT_URL).mock(
        return_value=httpx.Response(
            200, json=OK, headers={"Sforce-Limit-Info": "api-usage=14000/15000"}
        )
    )
    sf = client()
    sf.upsert_accounts([REC])
    assert (sf.api_used, sf.api_limit) == (14000, 15000)
    with pytest.raises(SalesforceLimitError):
        sf.upsert_accounts([REC])
    assert route.call_count == 1


@respx.mock
def test_auth_failure_is_clear_and_leaks_no_secret():
    body = {"error": "invalid_client", "error_description": "invalid client credentials"}
    auth = respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json=body))
    with pytest.raises(SalesforceAuthError) as err:
        client().upsert_accounts([REC])
    assert "invalid_client" in str(err.value)
    assert "csecret" not in str(err.value)
    assert auth.call_count == 1


@respx.mock
def test_create_note_posts_a_completed_task():
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.post(TASK_URL).mock(
        return_value=httpx.Response(201, json={"id": "00TX", "success": True})
    )
    assert client().create_note("001A", "Brief text") == "00TX"
    sent = json.loads(route.calls.last.request.content)
    assert sent["WhatId"] == "001A"
    assert sent["Description"] == "Brief text"
    assert sent["Status"] == "Completed"


@respx.mock
def test_changed_opportunities_are_paginated_and_parsed():
    respx.post(TOKEN_URL).mock(return_value=token())
    first = respx.get(QUERY_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "done": False,
                "nextRecordsUrl": "/services/data/v62.0/query/01gNEXT",
                "records": [
                    {
                        "Id": "006A",
                        "AccountId": "001A",
                        "StageName": "Qualification",
                        "LastStageChangeDate": "2026-12-05T10:00:00.000+0000",
                    }
                ],
            },
        )
    )
    respx.get(f"{QUERY_URL}/01gNEXT").mock(
        return_value=httpx.Response(
            200,
            json={
                "done": True,
                "records": [
                    {
                        "Id": "006B",
                        "AccountId": None,
                        "StageName": "Closed Won",
                        "LastStageChangeDate": "2026-12-05T11:30:00.000+0000",
                    }
                ],
            },
        )
    )
    changes = client().get_changed_opportunities(datetime(2026, 12, 1, tzinfo=UTC))
    assert [c.opportunity_id for c in changes] == ["006A", "006B"]
    assert [c.stage for c in changes] == ["Qualification", "Closed Won"]
    assert changes[0].changed_at == datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    assert changes[1].crm_account_id is None
    assert "SystemModstamp > 2026-12-01T00:00:00Z" in first.calls.last.request.url.params["q"]

@respx.mock
def test_new_opportunity_without_stage_change_date_uses_created_date():
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.get(QUERY_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "done": True,
                "records": [
                    {
                        "Id": "006C",
                        "AccountId": "001A",
                        "StageName": "Prospecting",
                        "LastStageChangeDate": None,
                        "CreatedDate": "2026-12-05T21:26:14.000+0000",
                    }
                ],
            },
        )
    )
    (change,) = client().get_changed_opportunities(datetime(2026, 12, 1, tzinfo=UTC))
    assert change.stage == "Prospecting"
    assert change.changed_at == datetime(2026, 12, 5, 21, 26, 14, tzinfo=UTC)