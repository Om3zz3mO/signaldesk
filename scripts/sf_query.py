import os
import sys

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

r = httpx.get(
    f"{base}/services/data/v62.0/query",
    params={"q": sys.argv[1]},
    headers={"Authorization": f"Bearer {token['access_token']}"},
)
print(r.status_code)
print(r.text[:2000])
