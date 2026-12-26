import json
import re

import httpx

from . import db, prompt
from .config import S
from .schemas import Action

SPLIT = re.compile(r"\baur\b|\band\b|\bphir\b|\bfir\b|,|;|\.", re.I)


class AIUnavailable(Exception):
    pass


def _clean(t):
    t = re.sub(r"<think>.*?</think>", "", t or "", flags=re.S | re.I)
    return re.sub(r"```(?:json)?", "", t).strip()


def _first_json(t):
    start = t.find("{")
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return t[start:i + 1]
    return None


def parse(text):
    j = _first_json(_clean(text))
    if not j:
        raise ValueError("no json found")
    data = json.loads(j)
    raw = data.get("actions", []) if isinstance(data, dict) else data
    out = []
    for r in raw:
        try:
            out.append(Action(**r))
        except Exception:
            continue
    if raw and not out:
        raise ValueError("no valid actions")
    return out


def _providers():
    out = []
    if S.keys and S.model:
        out.append((S.base_url, S.keys, [S.model, *S.fallback_models], S.timeout))
    if S.keys2 and S.model2:
        out.append((S.base_url2, S.keys2, [S.model2, *S.fallback_models2], S.timeout2))
    return out


def _cloud(messages):
    provs = _providers()
    if not provs:
        raise AIUnavailable("cloud not configured")
    last = "unknown"
    for base, keys, models, timeout in provs:
        for m in models:
            model_bad = False
            for k in keys:
                if model_bad:
                    break
                for _ in range(S.retries + 1):
                    body = {"model": m, "messages": messages, "temperature": 0.1, "max_tokens": 1500}
                    if S.json_mode:
                        body["response_format"] = {"type": "json_object"}
                    try:
                        r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {k}"},
                                       json=body, timeout=timeout)
                    except httpx.TimeoutException:
                        last = f"{m} timeout"
                        break  # slow endpoint: do not wait again, move on
                    except httpx.HTTPError as e:
                        last = type(e).__name__
                        continue
                    if r.status_code == 200:
                        return (r.json()["choices"][0]["message"].get("content") or ""), m
                    last = f"{m} HTTP {r.status_code}"
                    if r.status_code == 404:
                        model_bad = True
                    if r.status_code in (400, 401, 403, 404, 429):
                        break
    raise AIUnavailable(last)


def _ollama(messages):
    if not (S.ollama_url and S.ollama_model):
        raise AIUnavailable("ollama not configured")
    body = {"model": S.ollama_model, "messages": messages, "stream": False, "format": "json",
            "think": S.ollama_think, "options": {"temperature": 0.1}}
    try:
        r = httpx.post(S.ollama_url.rstrip("/") + "/api/chat", json=body, timeout=max(S.timeout, 180))
        if r.status_code == 400:  # model may not support the think flag
            body.pop("think")
            r = httpx.post(S.ollama_url.rstrip("/") + "/api/chat", json=body, timeout=max(S.timeout, 180))
    except httpx.HTTPError as e:
        raise AIUnavailable(f"ollama {type(e).__name__}")
    if r.status_code != 200:
        raise AIUnavailable(f"ollama HTTP {r.status_code}")
    return r.json()["message"]["content"], S.ollama_model


def _mock(transcript):
    parts = [p.strip() for p in SPLIT.split(transcript) if p.strip()]
    return [Action(action="add", text=p, list_id="inbox", confidence=0.3) for p in parts]


def extract(transcript, ctx):
    if S.use_mock:
        return _mock(transcript), {"model": "mock"}
    msgs = [{"role": "system", "content": prompt.build(ctx, ctx.get("now") or db.now())},
            {"role": "user", "content": transcript}]
    errs = []
    for backend in (_cloud, _ollama):
        try:
            for _ in range(2):
                text, model = backend(msgs)
                try:
                    return parse(text), {"model": model}
                except Exception:
                    msgs = msgs + [{"role": "assistant", "content": text[:500]},
                                   {"role": "user", "content": "Invalid. Reply with ONLY the JSON object."}]
            errs.append("invalid output")
        except AIUnavailable as e:
            errs.append(str(e))
    raise AIUnavailable("; ".join(errs))


def audit_missing(transcript, saved):
    msgs = [{"role": "system", "content": 'You check task extraction. Reply ONLY with JSON {"missing": ["..."]}. '
             "List any distinct task or item the user mentioned that is NOT covered by the saved items. "
             "Empty list if nothing is missing."},
            {"role": "user", "content": json.dumps({"transcript": transcript, "saved": saved}, ensure_ascii=False)}]
    text, _ = _ollama(msgs)
    data = json.loads(_first_json(_clean(text)))
    return [str(x) for x in data.get("missing", []) if str(x).strip()]
