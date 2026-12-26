"""Usage: python eval/ping.py <model> [model...]    (provider 1)
        python eval/ping.py 2 <model> [model...]  (provider 2)"""
import os
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.config import S  # noqa: E402

args = sys.argv[1:]
if args and args[0] in ("1", "2"):
    which, args = args[0], args[1:]
else:
    which = "1"
base, key = (S.base_url, S.keys[0]) if which == "1" else (S.base_url2, S.keys2[0])
for m in args or [S.model if which == "1" else S.model2]:
    t = time.time()
    try:
        r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"},
                       json={"model": m, "messages": [{"role": "user", "content": 'Reply with only this JSON: {"ok": true}'}],
                             "max_tokens": 200, "temperature": 0.1}, timeout=60)
        out = r.json()["choices"][0]["message"].get("content") if r.status_code == 200 else r.text[:150]
        print(f"{m}: HTTP {r.status_code} in {time.time()-t:.1f}s -> {str(out)[:100]!r}")
    except Exception as e:
        print(f"{m}: {type(e).__name__} after {time.time()-t:.1f}s")
