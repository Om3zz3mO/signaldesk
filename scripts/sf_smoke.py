import os

import httpx

base = os.environ["SF_INSTANCE_URL"].strip().rstrip("/")
if not base.startswith("http"):
    base = "https://" + base

token = httpx.post(
    f"{base}/services/oauth2/token",
    data={
        "grant_type": "client_credentials",
        "client_id": os.environ["SF_CLIENT_ID"].strip(),
        "client_secret": os.environ["SF_CLIENT_SECRET"].strip(),
    },
).json()
if "access_token" not in token:
    raise SystemExit(f"token request failed: {token}")
print("token OK")

r = httpx.get(
    f"{base}/services/data/v62.0/query",
    params={"q": "SELECT COUNT() FROM Account WHERE SignalDesk_Id__c != null"},
    headers={"Authorization": f"Bearer {token['access_token']}"},
)
body = r.json() if r.status_code == 200 else {}
print(r.status_code, body.get("totalSize", r.text[:300]))
