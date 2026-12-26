"""Usage: python eval/list_models.py [1|2]   (which provider's model list)"""
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.config import S  # noqa: E402

which = sys.argv[1] if len(sys.argv) > 1 else "1"
base, keys = (S.base_url, S.keys) if which == "1" else (S.base_url2, S.keys2)
r = httpx.get(f"{base}/models", headers={"Authorization": f"Bearer {keys[0]}"}, timeout=30)
print("HTTP", r.status_code)
if r.status_code == 200:
    for m in sorted(x["id"] for x in r.json()["data"]):
        print(m)
