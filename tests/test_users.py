import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient

from app import stt
from app.config import S
from app.main import app

ADM = {"X-Token": "admin-secret"}


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "app_token", "admin-secret")
    monkeypatch.setattr(S, "db_path", str(tmp_path / "admin.db"))
    monkeypatch.setattr(S, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(S, "use_mock", True)
    monkeypatch.setattr(S, "user_daily_limit", 60)
    return TestClient(app)


def friend(c, name="Rahul"):
    t = c.post("/admin/users", json={"name": name}, headers=ADM).json()["token"]
    return {"X-Token": t}


def inbox(c, h):
    return [i["text"] for i in c.get("/inbox", headers=h).json()]


def test_each_user_sees_only_their_own_data(c):
    f1, f2 = friend(c, "A"), friend(c, "B")
    c.post("/voice", json={"transcript": "doodh lena hai"}, headers=ADM)
    c.post("/voice", json={"transcript": "jeans leni hai"}, headers=f1)
    c.post("/voice", json={"transcript": "ande lene hai"}, headers=f2)
    assert inbox(c, ADM) == ["doodh lena hai"]
    assert inbox(c, f1) == ["jeans leni hai"]
    assert inbox(c, f2) == ["ande lene hai"]


def test_audio_endpoint_is_isolated_too(c, monkeypatch):
    f = friend(c)
    monkeypatch.setattr(stt, "transcribe", lambda *a, **k: "bread lena hai")
    r = c.post("/voice/audio", files={"file": ("v.webm", b"x" * 3000, "audio/webm")}, headers=f)
    assert r.status_code == 200
    assert inbox(c, f) == ["bread lena hai"] and inbox(c, ADM) == []


def test_friend_cannot_use_admin_endpoints(c):
    f = friend(c)
    assert c.get("/admin/users", headers=f).status_code == 403
    assert c.post("/admin/users", json={"name": "x"}, headers=f).status_code == 403
    assert c.get("/admin/users", headers=ADM).status_code == 200


def test_me_and_wrong_token(c):
    f = friend(c, "Rahul")
    assert c.get("/me", headers=f).json() == {"name": "Rahul", "admin": False}
    assert c.get("/me", headers=ADM).json()["admin"] is True
    assert c.get("/me", headers={"X-Token": "nope"}).status_code == 401
    assert c.get("/me").status_code == 401


def test_disable_enable_and_reset(c):
    f = friend(c)
    uid = c.get("/admin/users", headers=ADM).json()[0]["id"]
    c.post(f"/admin/users/{uid}/disable", headers=ADM)
    assert c.get("/lists", headers=f).status_code == 401
    c.post(f"/admin/users/{uid}/enable", headers=ADM)
    assert c.get("/lists", headers=f).status_code == 200
    new = c.post(f"/admin/users/{uid}/reset", headers=ADM).json()["token"]
    assert c.get("/lists", headers=f).status_code == 401
    assert c.get("/lists", headers={"X-Token": new}).status_code == 200


def test_daily_limit_applies_to_friends_not_admin(c, monkeypatch):
    monkeypatch.setattr(S, "user_daily_limit", 2)
    f = friend(c)
    codes = [c.post("/voice", json={"transcript": "kuch lena hai"}, headers=f).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert all(c.post("/voice", json={"transcript": "kuch lena hai"}, headers=ADM).status_code == 200 for _ in range(4))


def test_friend_gets_default_lists(c):
    f = friend(c)
    names = [l["name"] for l in c.get("/lists", headers=f).json()]
    assert "Inbox" in names and "Shopping" in names


def test_tokens_are_stored_hashed(c, tmp_path):
    f = friend(c)
    import sqlite3
    raw = sqlite3.connect(os.path.join(S.data_dir, "users.db")).execute("SELECT token_hash FROM users").fetchone()[0]
    assert raw != f["X-Token"] and len(raw) == 64


def test_delete_user_removes_everything(c):
    f = friend(c, "Test")
    c.post("/voice", json={"transcript": "doodh lena hai"}, headers=f)
    uid = c.get("/admin/users", headers=ADM).json()[0]["id"]
    db_file = os.path.join(S.data_dir, f"{uid}.db")
    assert os.path.exists(db_file)
    assert c.delete(f"/admin/users/{uid}", headers=f).status_code == 403
    assert c.delete(f"/admin/users/{uid}", headers=ADM).status_code == 200
    assert not os.path.exists(db_file)
    assert c.get("/admin/users", headers=ADM).json() == []
    assert c.get("/lists", headers=f).status_code == 401
    assert c.delete(f"/admin/users/{uid}", headers=ADM).status_code == 404
    assert inbox(c, ADM) == []
