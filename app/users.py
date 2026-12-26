"""Friends/users: each user gets their own token (stored hashed) and their own database file."""
import hashlib
import os
import secrets
import sqlite3

from . import db
from .config import S


def _conn():
    os.makedirs(S.data_dir, exist_ok=True)
    c = sqlite3.connect(os.path.join(S.data_dir, "users.db"), check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT UNIQUE,
                       disabled INTEGER DEFAULT 0, created_at TEXT);
                       CREATE TABLE IF NOT EXISTS usage(user_id TEXT, day TEXT, n INTEGER DEFAULT 0, PRIMARY KEY(user_id, day));""")
    return c


def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def path_for(user_id):
    return os.path.join(S.data_dir, f"{user_id}.db")


def create(name):
    token, uid = secrets.token_hex(12), db.uid("u")
    c = _conn()
    with c:
        c.execute("INSERT INTO users(id,name,token_hash,created_at) VALUES(?,?,?,?)",
                  (uid, name.strip()[:40], _h(token), db.now().isoformat()))
    return {"id": uid, "name": name.strip()[:40], "token": token}


def find(token):
    r = _conn().execute("SELECT id,name FROM users WHERE token_hash=? AND disabled=0", (_h(token),)).fetchone()
    return dict(r) if r else None


def listing():
    day = db.now().date().isoformat()
    return [dict(r) for r in _conn().execute(
        "SELECT u.id,u.name,u.disabled,u.created_at,COALESCE(g.n,0) AS today FROM users u "
        "LEFT JOIN usage g ON g.user_id=u.id AND g.day=? ORDER BY u.created_at", (day,))]


def set_disabled(uid, flag):
    c = _conn()
    with c:
        c.execute("UPDATE users SET disabled=? WHERE id=?", (1 if flag else 0, uid))


def reset(uid):
    c = _conn()
    row = c.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return None
    token = secrets.token_hex(12)
    with c:
        c.execute("UPDATE users SET token_hash=? WHERE id=?", (_h(token), uid))
    return {"id": uid, "name": row["name"], "token": token}


def hit(uid):
    """Count one command for today. False if the daily limit is used up."""
    day = db.now().date().isoformat()
    c = _conn()
    with c:
        c.execute("INSERT OR IGNORE INTO usage(user_id,day,n) VALUES(?,?,0)", (uid, day))
        n = c.execute("SELECT n FROM usage WHERE user_id=? AND day=?", (uid, day)).fetchone()["n"]
        if n >= S.user_daily_limit:
            return False
        c.execute("UPDATE usage SET n=n+1 WHERE user_id=? AND day=?", (uid, day))
    return True


def delete(uid):
    """Remove the user, their usage counters and their whole database file. Cannot be undone."""
    c = _conn()
    row = c.execute("SELECT id FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return False
    base = path_for(row["id"])
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            os.remove(base + suffix)
        except FileNotFoundError:
            pass
    with c:
        c.execute("DELETE FROM usage WHERE user_id=?", (row["id"],))
        c.execute("DELETE FROM users WHERE id=?", (row["id"],))
    return True
