import re
import sqlite3
import uuid
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import S

_path = ContextVar("db_path", default=None)

SCHEMA = """
CREATE TABLE IF NOT EXISTS lists(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '',
  is_system INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS items(
  id TEXT PRIMARY KEY, list_id TEXT NOT NULL REFERENCES lists(id),
  text TEXT NOT NULL, raw_transcript TEXT, status TEXT DEFAULT 'open',
  deadline TEXT, deadline_precision TEXT, confidence REAL DEFAULT 0,
  suggested_list_id TEXT, needs_review INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0,
  batch TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS action_log(
  batch_id TEXT PRIMARY KEY, transcript TEXT, actions_json TEXT,
  inverse_json TEXT, undone INTEGER DEFAULT 0, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_items ON items(list_id, status, deleted);
"""

SEED = [
    ("shopping", "Shopping", "Kapde, groceries, gadgets, kuch bhi khareedna"),
    ("learning", "Learning", "Courses, certifications, books, skills seekhna"),
    ("errands", "Errands", "Chhote kaam, laundry, bills, appointments, calls"),
    ("goals", "Goals & Projects", "Long-term goals, project steps, ideas"),
]


def now():
    return datetime.now(ZoneInfo(S.tz))


def uid(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20] or "list"
    return f"{s}-{uuid.uuid4().hex[:4]}"


def init(path=None):
    c = sqlite3.connect(path or _path.get() or S.db_path, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    ts = now().isoformat()
    c.execute("INSERT OR IGNORE INTO lists(id,name,description,is_system,created_at) VALUES('inbox','Inbox','Unsorted or unsure items',1,?)", (ts,))
    if c.execute("SELECT COUNT(*) FROM lists").fetchone()[0] == 1:
        for i, n, d in SEED:
            c.execute("INSERT INTO lists(id,name,description,is_system,created_at) VALUES(?,?,?,0,?)", (i, n, d, ts))
    c.commit()
    return c
