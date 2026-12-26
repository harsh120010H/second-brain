import difflib
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import db, llm
from .config import S

NEW_LIST_RE = re.compile(
    r"(nayi|naya|nai|new)\s+(list|group)|(list|group)\s+(bana|banao|banana|create|make)|"
    r"(bana|banao|make|create)\s+(ek\s+|a\s+)?(list|group)", re.I)
SPLIT_RE = re.compile(r"\baur\b|\band\b|\bphir\b|\bfir\b|\bthen\b|,|;|\.", re.I)
PRECISIONS = {"exact", "day", "month", "year"}


def context(c):
    lists = [dict(id=r["id"], name=r["name"], description=r["description"])
             for r in c.execute("SELECT id,name,description FROM lists ORDER BY is_system, name")]
    items = [dict(id=r["id"], text=r["text"], list_id=r["list_id"], deadline=r["deadline"]) for r in c.execute(
        "SELECT id,text,list_id,deadline FROM items WHERE status='open' AND deleted=0 ORDER BY created_at DESC LIMIT 80")]
    return {"lists": lists, "items": items}


STOP = {"lena", "leni", "lene", "karna", "karni", "karne", "krna", "krne", "karo", "krdo", "kardo", "dekhna",
        "dekhte", "jaana", "jana", "hona", "chahiye", "kharid", "kharidni", "kharidna", "kharidne", "mujhe", "mere",
        "abhi", "wala", "wali", "liye", "apne", "usse", "pehle", "dimaag", "bhi"}


def _covered(seg, hay):
    """Is this part of the transcript reflected in what we saved? Non-Latin text can't be verified -> False."""
    if not re.search(r"[a-zA-Z]", seg):
        return False
    words = [w for w in re.findall(r"\w+", seg.lower()) if len(w) > 3 and w not in STOP]
    if not words:
        return True
    return any(w in hay for w in words)


def _missing(transcript, texts, n):
    """Parts of the transcript that no saved item reflects."""
    segs = [p.strip() for p in SPLIT_RE.split(transcript) if len(p.split()) >= 2]
    if n == 0:
        return [transcript.strip()]
    if n >= len(segs):
        return []
    hay = " ".join(texts).lower()
    return [s for s in segs if not _covered(s, hay)]


def _find_list(ref, lists):
    if not ref:
        return None
    if ref in lists:
        return ref
    names = {v["name"].lower(): k for k, v in lists.items()}
    m = difflib.get_close_matches(ref.lower(), list(names), n=1, cutoff=0.8)
    return names[m[0]] if m else None


def _norm_deadline(a, n=None):
    """-> (stored_value, precision, warning)"""
    if not a.deadline:
        return None, None, None
    try:
        dt = datetime.fromisoformat(a.deadline)
    except ValueError:
        return None, None, f"deadline samajh nahi aayi, ignore ki: {a.deadline}"
    tz = ZoneInfo(S.tz)
    p = a.deadline_precision if a.deadline_precision in PRECISIONS else ("exact" if "T" in a.deadline else "day")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    n, warn = (n or db.now()), None
    if p == "exact":
        if dt < n:
            warn = f"'{a.text}' ka time nikal chuka hai, check kar"
        return dt.isoformat(), p, warn
    if dt.date() < n.date():
        warn = f"'{a.text}' ki date nikal chuki hai, check kar"
    return dt.date().isoformat(), p, warn


def apply(c, batch, transcript, actions, model="?", now=None):
    ts = db.now().isoformat()
    spoken = now or db.now()
    lists = {r["id"]: dict(r) for r in c.execute("SELECT * FROM lists")}
    inv, results, warns = [], [], []
    state = {"created": None, "show": None}
    allow_new = bool(NEW_LIST_RE.search(transcript))
    seen = set()

    def resolve(ref):
        if ref == "new":
            return state["created"]
        return _find_list(ref, lists)

    def res(action, row_id=None, text=None, list_id=None, **kw):
        d = {"action": action, "item_id": row_id, "text": text, "list_id": list_id,
             "list_name": lists[list_id]["name"] if list_id in lists else None,
             "to_inbox": list_id == "inbox", "suggested_list_id": None,
             "deadline": None, "deadline_precision": None}
        d.update(kw)
        results.append(d)

    def insert(list_id, text, a=None, sugg=None, review=0):
        iid = db.uid("i")
        dl, pr, w = _norm_deadline(a, spoken) if a else (None, None, None)
        if w:
            warns.append(w)
        c.execute("INSERT INTO items(id,list_id,text,raw_transcript,status,deadline,deadline_precision,confidence,"
                  "suggested_list_id,needs_review,batch,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (iid, list_id, text, transcript, "open", dl, pr, a.confidence if a else 0, sugg, review, batch, ts, ts))
        inv.append({"t": "item_del", "id": iid})
        return iid, dl, pr

    def update(row, **new):
        inv.append({"t": "item_set", "id": row["id"], "old": {k: row[k] for k in new}})
        sets = ",".join(f"{k}=?" for k in new)
        c.execute(f"UPDATE items SET {sets}, updated_at=? WHERE id=?", (*new.values(), ts, row["id"]))

    def get_item(a):
        if not a.item_id:
            return None
        return c.execute("SELECT * FROM items WHERE id=? AND deleted=0", (a.item_id,)).fetchone()

    with c:
        for a in actions:
            if a.note:
                warns.append(a.note)
            if a.action == "create_list":
                name = (a.name or "").strip()
                if not allow_new:
                    warns.append(f"Nayi list '{name}' ignore ki: tune explicitly nahi boli thi")
                elif name:
                    existing = _find_list(name, lists)
                    if existing:
                        state["created"] = existing
                        warns.append(f"List '{name}' pehle se hai, wahi use ki")
                    else:
                        lid = db.slug(name)
                        c.execute("INSERT INTO lists(id,name,description,is_system,created_at) VALUES(?,?,?,0,?)",
                                  (lid, name, a.description or "", ts))
                        lists[lid] = {"id": lid, "name": name, "description": a.description or ""}
                        inv.append({"t": "list_del", "id": lid})
                        state["created"] = lid
                        res("create_list", text=name, list_id=lid)
            elif a.action == "add":
                text = (a.text or "").strip()
                if not text or text.lower() in seen:
                    continue
                seen.add(text.lower())
                target = resolve(a.list_id)
                sugg = None
                if target in (None, "inbox") or a.confidence < S.conf:
                    sugg = target if target not in (None, "inbox") else None
                    target = "inbox"
                iid, dl, pr = insert(target, text, a, sugg)
                res("add", iid, text, target, suggested_list_id=sugg, deadline=dl, deadline_precision=pr)
            elif a.action == "show":
                lid = resolve(a.list_id)
                if lid:
                    state["show"] = lid
                    res("show", list_id=lid)
                else:
                    warns.append(f"Show: list nahi mili ({a.list_id})")
            else:  # complete / edit / move / delete
                row = get_item(a)
                if not row:
                    warns.append(f"{a.action}: item nahi mila, kuch nahi badla")
                    continue
                if a.confidence < S.conf and a.action in ("delete", "move"):
                    warns.append(f"{a.action} skip kiya (pakka nahi tha): {row['text']}")
                    continue
                if a.action == "complete":
                    update(row, status="done")
                    res("complete", row["id"], row["text"], row["list_id"])
                elif a.action == "delete":
                    update(row, deleted=1)
                    res("delete", row["id"], row["text"], row["list_id"])
                elif a.action == "move":
                    target = resolve(a.list_id)
                    if not target:
                        warns.append(f"move: list nahi mili ({a.list_id})")
                        continue
                    update(row, list_id=target, suggested_list_id=None)
                    res("move", row["id"], row["text"], target)
                elif a.action == "edit":
                    new = {}
                    if a.text:
                        new["text"] = a.text.strip()
                    if a.deadline:
                        dl, pr, w = _norm_deadline(a, spoken)
                        if w:
                            warns.append(w)
                        if dl:
                            new["deadline"], new["deadline_precision"] = dl, pr
                    if new:
                        update(row, **new)
                        res("edit", row["id"], new.get("text", row["text"]), row["list_id"],
                            deadline=new.get("deadline"), deadline_precision=new.get("deadline_precision"))

        # Safety net: anything not reflected in saved items goes to Inbox, flagged, one item per missed part
        done = [r for r in results if r["action"] != "show"]
        miss = [] if state["show"] else _missing(transcript, [r["text"] or "" for r in done], len(done))
        for seg in miss:
            iid, _, _ = insert("inbox", seg, review=1)
            res("review", iid, seg, "inbox")
        if miss:
            warns.append("Ye samajh nahi aaya, Inbox mein flag karke rakha: " + " | ".join(f"'{m[:50]}'" for m in miss))

        c.execute("INSERT INTO action_log(batch_id,transcript,actions_json,inverse_json,created_at) VALUES(?,?,?,?,?)",
                  (batch, transcript, json.dumps([a.model_dump() for a in actions], ensure_ascii=False),
                   json.dumps(inv), ts))
    return {"batch_id": batch, "results": results, "show_list_id": state["show"], "warnings": warns,
            "ai_unavailable": False, "model": model}


def _save_raw(c, batch, transcript, note):
    ts = db.now().isoformat()
    iid = db.uid("i")
    with c:
        c.execute("INSERT INTO items(id,list_id,text,raw_transcript,needs_review,batch,created_at,updated_at) "
                  "VALUES(?,?,?,?,1,?,?,?)", (iid, "inbox", transcript, transcript, batch, ts, ts))
        c.execute("INSERT INTO action_log(batch_id,transcript,actions_json,inverse_json,created_at) VALUES(?,?,?,?,?)",
                  (batch, transcript, "[]", json.dumps([{"t": "item_del", "id": iid}]), ts))
    return {"batch_id": batch, "results": [{"action": "raw", "item_id": iid, "text": transcript, "list_id": "inbox",
            "list_name": "Inbox", "to_inbox": True, "suggested_list_id": None, "deadline": None,
            "deadline_precision": None}], "show_list_id": None, "warnings": [note],
            "ai_unavailable": True, "model": None}


def process(transcript, llm_fn=None, path=None, now=None):
    c = db.init(path)
    batch = db.uid("b")
    try:
        fn = llm_fn or llm.extract
        ctx = context(c)
        if now:
            ctx["now"] = now
        actions, meta = fn(transcript, ctx)
    except llm.AIUnavailable as e:
        return _save_raw(c, batch, transcript, f"AI abhi available nahi ({e}). Transcript Inbox mein safe hai.")
    real = [a for a in actions if a.action != "show"]
    if len(real) == len(actions):  # not a 'show' command -> one recovery pass for parts the model skipped
        miss = _missing(transcript, [a.text or a.name or "" for a in real], len(real))
        if miss:
            try:
                extra, _ = fn(" . ".join(miss), ctx)
                actions = actions + extra
            except llm.AIUnavailable:
                pass
    return apply(c, batch, transcript, actions, meta.get("model", "?"), now)


def undo(c, batch_id=None):
    q = "SELECT * FROM action_log WHERE undone=0" + (" AND batch_id=?" if batch_id else "") + \
        " ORDER BY created_at DESC, rowid DESC LIMIT 1"
    row = c.execute(q, (batch_id,) if batch_id else ()).fetchone()
    if not row:
        return None
    ops = json.loads(row["inverse_json"])
    with c:
        for op in reversed(ops):
            if op["t"] == "item_del":
                c.execute("DELETE FROM items WHERE id=?", (op["id"],))
            elif op["t"] == "list_del":
                c.execute("DELETE FROM lists WHERE id=?", (op["id"],))
            elif op["t"] == "item_set":
                sets = ",".join(f"{k}=?" for k in op["old"])
                if sets:
                    c.execute(f"UPDATE items SET {sets} WHERE id=?", (*op["old"].values(), op["id"]))
        c.execute("UPDATE action_log SET undone=1 WHERE batch_id=?", (row["batch_id"],))
    return {"batch_id": row["batch_id"], "undone_ops": len(ops)}


def audit(batch_id, transcript, path=None):
    """Background: local Ollama model checks if anything was missed. Fails silently."""
    if not (S.ollama_audit and S.ollama_url):
        return
    try:
        c = db.init(path)
        saved = [r["text"] for r in c.execute("SELECT text FROM items WHERE batch=? AND needs_review=0", (batch_id,))]
        missing = llm.audit_missing(transcript, saved)
        if not missing:
            return
        ts = db.now().isoformat()
        log = c.execute("SELECT inverse_json FROM action_log WHERE batch_id=?", (batch_id,)).fetchone()
        inv = json.loads(log["inverse_json"]) if log else []
        with c:
            for m in missing:
                iid = db.uid("i")
                c.execute("INSERT INTO items(id,list_id,text,raw_transcript,needs_review,batch,created_at,updated_at) "
                          "VALUES(?,?,?,?,1,?,?,?)", (iid, "inbox", m, transcript, batch_id, ts, ts))
                inv.append({"t": "item_del", "id": iid})
            c.execute("UPDATE action_log SET inverse_json=? WHERE batch_id=?", (json.dumps(inv), batch_id))
    except Exception:
        return
