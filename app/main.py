import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import db, engine, stt, users
from .config import S

app = FastAPI(title="Silent Second Brain")

PUBLIC = {"/", "/index.html", "/sw.js", "/manifest.json", "/icon-192.png", "/icon-512.png", "/ping"}


@app.middleware("http")
async def token_guard(request: Request, call_next):
    request.state.user = {"id": "admin", "name": "Admin", "admin": True}
    ctx = None
    if S.app_token and request.method != "OPTIONS" and request.url.path not in PUBLIC:
        tok = request.headers.get("x-token", "")
        if not hmac.compare_digest(tok, S.app_token):
            u = users.find(tok) if tok else None
            if not u:
                return JSONResponse({"detail": "Token chahiye ya galat hai"}, status_code=401)
            request.state.user = {"id": u["id"], "name": u["name"], "admin": False}
            ctx = db._path.set(users.path_for(u["id"]))
    try:
        return await call_next(request)
    finally:
        if ctx is not None:
            db._path.reset(ctx)


def _limit(request):
    u = request.state.user
    if not u["admin"] and not users.hit(u["id"]):
        raise HTTPException(429, "Aaj ke commands ki limit khatam ho gayi, kal dobara try kar.")


def _audit_path(request):
    u = request.state.user
    return None if u["admin"] else users.path_for(u["id"])


def _admin(request):
    if not request.state.user["admin"]:
        raise HTTPException(403, "Ye sirf admin ke liye hai")


@app.get("/ping")
def ping():
    return {"ok": True}


def _spoken(s):
    """When the user actually spoke (queued offline commands). Ignored if missing, future or older than 7 days."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    d, n = d.astimezone(ZoneInfo(S.tz)), db.now()
    return None if (d > n + timedelta(minutes=5) or d < n - timedelta(days=7)) else min(d, n)


class Voice(BaseModel):
    transcript: str
    spoken_at: Optional[str] = None


class NewList(BaseModel):
    name: str
    description: str = ""


class Assign(BaseModel):
    list_id: str


class ItemPatch(BaseModel):
    text: Optional[str] = None
    list_id: Optional[str] = None
    deadline: Optional[str] = None
    deadline_precision: Optional[str] = None


def _rows(q, args=()):
    c = db.init()
    return [dict(r) for r in c.execute(q, args)]


@app.get("/health")
def health():
    return {"ok": True, "mock": S.use_mock, "cloud_keys": len(S.keys), "model": S.model or None,
            "fallback_models": S.fallback_models, "ollama": bool(S.ollama_url and S.ollama_model),
            "audit": S.ollama_audit}


@app.post("/voice")
def voice(v: Voice, bg: BackgroundTasks, request: Request):
    t = v.transcript.strip()
    if not t:
        raise HTTPException(400, "empty transcript")
    _limit(request)
    out = engine.process(t, now=_spoken(v.spoken_at))
    out["transcript"] = t
    if S.ollama_audit and not out["ai_unavailable"]:
        bg.add_task(engine.audit, out["batch_id"], t, _audit_path(request))
    return out


@app.post("/voice/audio")
async def voice_audio(bg: BackgroundTasks, request: Request, file: UploadFile = File(...), spoken_at: Optional[str] = Form(None)):
    data = await file.read()
    if len(data) < 1500:
        raise HTTPException(422, "Audio bahut chhota tha, dobara bol")
    _limit(request)
    try:
        text = await run_in_threadpool(stt.transcribe, data, file.filename or "voice.webm", file.content_type)
    except stt.STTError as e:
        raise HTTPException(502, f"Awaaz text nahi ban paayi ({e})")
    if not text:
        raise HTTPException(422, "Kuch sunai nahi diya, dobara bol")
    when = _spoken(spoken_at)
    out = await run_in_threadpool(lambda: engine.process(text, now=when))
    out["transcript"] = text
    if S.ollama_audit and not out["ai_unavailable"]:
        bg.add_task(engine.audit, out["batch_id"], text, _audit_path(request))
    return out


class NewUser(BaseModel):
    name: str


@app.get("/me")
def me(request: Request):
    u = request.state.user
    return {"name": u["name"], "admin": u["admin"]}


@app.get("/admin/users")
def admin_users(request: Request):
    _admin(request)
    return users.listing()


@app.post("/admin/users")
def admin_add_user(b: NewUser, request: Request):
    _admin(request)
    if not b.name.strip():
        raise HTTPException(400, "Naam daal")
    return users.create(b.name)


@app.post("/admin/users/{uid}/disable")
def admin_disable(uid: str, request: Request):
    _admin(request)
    users.set_disabled(uid, True)
    return {"ok": True}


@app.post("/admin/users/{uid}/enable")
def admin_enable(uid: str, request: Request):
    _admin(request)
    users.set_disabled(uid, False)
    return {"ok": True}


@app.post("/admin/users/{uid}/reset")
def admin_reset(uid: str, request: Request):
    _admin(request)
    r = users.reset(uid)
    if not r:
        raise HTTPException(404, "User nahi mila")
    return r


@app.delete("/admin/users/{uid}")
def admin_delete(uid: str, request: Request):
    _admin(request)
    if not users.delete(uid):
        raise HTTPException(404, "User nahi mila")
    return {"ok": True}


@app.post("/undo")
def undo(batch_id: Optional[str] = None):
    r = engine.undo(db.init(), batch_id)
    if not r:
        raise HTTPException(404, "kuch undo karne ko nahi")
    return r


@app.get("/lists")
def lists():
    return _rows("SELECT l.id,l.name,l.description,l.is_system,(SELECT COUNT(*) FROM items i WHERE i.list_id=l.id "
                 "AND i.status='open' AND i.deleted=0) AS open_count FROM lists l ORDER BY l.is_system DESC, l.name")


@app.post("/lists")
def create_list(b: NewList):
    c = db.init()
    lid = db.slug(b.name)
    with c:
        c.execute("INSERT INTO lists(id,name,description,is_system,created_at) VALUES(?,?,?,0,?)",
                  (lid, b.name.strip(), b.description, db.now().isoformat()))
    return {"id": lid}


@app.get("/lists/{list_id}/items")
def list_items(list_id: str):
    return _rows("SELECT * FROM items WHERE list_id=? AND deleted=0 ORDER BY status, created_at DESC", (list_id,))


@app.get("/inbox")
def inbox():
    return _rows("SELECT * FROM items WHERE list_id='inbox' AND deleted=0 AND status='open' ORDER BY created_at DESC")


@app.post("/inbox/{item_id}/assign")
def assign(item_id: str, b: Assign):
    c = db.init()
    with c:
        c.execute("UPDATE items SET list_id=?, suggested_list_id=NULL, needs_review=0, updated_at=? WHERE id=?",
                  (b.list_id, db.now().isoformat(), item_id))
    return {"ok": True}


@app.get("/upcoming")
def upcoming():
    return _rows("SELECT * FROM items WHERE deadline IS NOT NULL AND status='open' AND deleted=0 ORDER BY deadline")


@app.post("/items/{item_id}/toggle")
def toggle(item_id: str):
    c = db.init()
    with c:
        c.execute("UPDATE items SET status=CASE status WHEN 'open' THEN 'done' ELSE 'open' END, updated_at=? WHERE id=?",
                  (db.now().isoformat(), item_id))
    return {"ok": True}


@app.patch("/items/{item_id}")
def patch_item(item_id: str, b: ItemPatch):
    new = {k: v for k, v in b.model_dump().items() if v is not None}
    if not new:
        return {"ok": True}
    c = db.init()
    with c:
        c.execute(f"UPDATE items SET {','.join(f'{k}=?' for k in new)}, updated_at=? WHERE id=?",
                  (*new.values(), db.now().isoformat(), item_id))
    return {"ok": True}


@app.delete("/items/{item_id}")
def delete_item(item_id: str):
    c = db.init()
    with c:
        c.execute("UPDATE items SET deleted=1, updated_at=? WHERE id=?", (db.now().isoformat(), item_id))
    return {"ok": True}


if os.path.isdir("web"):
    app.mount("/", StaticFiles(directory="web", html=True), name="web")
