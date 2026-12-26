import httpx

from .config import S


class STTError(Exception):
    pass


SILENCE_JUNK = {"thank you", "thanks for watching", "you", "bye", "thank you for watching"}


def _keys():
    if S.stt_keys:
        return S.stt_keys, S.stt_base_url
    for base, keys in ((S.base_url, S.keys), (S.base_url2, S.keys2)):
        if "groq.com" in base and keys:
            return keys, base
    return [], S.stt_base_url


def transcribe(data, filename="voice.webm", content_type="audio/webm"):
    keys, base = _keys()
    if not keys:
        raise STTError("Groq key nahi mili (STT_API_KEYS ya LLM_API_KEYS check kar)")
    form = {"model": S.stt_model, "temperature": "0", "response_format": "json", "prompt": S.stt_prompt}
    if S.stt_language:
        form["language"] = S.stt_language
    last = "unknown"
    for k in keys:
        try:
            r = httpx.post(f"{base}/audio/transcriptions", headers={"Authorization": f"Bearer {k}"},
                           files={"file": (filename, data, content_type or "audio/webm")}, data=form, timeout=60)
        except httpx.HTTPError as e:
            last = type(e).__name__
            continue
        if r.status_code == 200:
            text = (r.json().get("text") or "").strip()
            return "" if text.lower().strip(" .!?") in SILENCE_JUNK else text
        last = f"HTTP {r.status_code}"
        if r.status_code not in (401, 403, 429):
            break
    raise STTError(last)
