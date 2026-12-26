import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient

from app import db, engine, main
from app.config import S
from app.schemas import Action


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "db_path", str(tmp_path / "s.db"))
    monkeypatch.setattr(S, "use_mock", True)
    return TestClient(main.app)


def test_token_guard(client, monkeypatch):
    monkeypatch.setattr(S, "app_token", "s3cret")
    assert client.get("/lists").status_code == 401
    assert client.get("/lists", headers={"X-Token": "wrong"}).status_code == 401
    assert client.get("/lists", headers={"X-Token": "s3cret"}).status_code == 200
    assert client.get("/").status_code == 200 and client.get("/ping").status_code == 200
    assert client.get("/sw.js").status_code == 200 and client.get("/manifest.json").status_code == 200


def test_no_token_configured_means_open(client):
    assert client.get("/lists").status_code == 200


def test_spoken_at_rules():
    n = db.now()
    assert main._spoken(None) is None and main._spoken("garbage") is None
    assert main._spoken((n + timedelta(hours=2)).isoformat()) is None
    assert main._spoken((n - timedelta(days=30)).isoformat()) is None
    ok = main._spoken((n - timedelta(hours=3)).astimezone().isoformat())
    assert ok is not None and ok < n


def test_spoken_time_reaches_the_model(tmp_path):
    seen = {}

    def fake(t, ctx):
        seen["now"] = ctx.get("now")
        return [Action(action="add", text="Kuch", list_id="inbox", confidence=0.9)], {"model": "fake"}

    when = db.now() - timedelta(hours=5)
    engine.process("kuch lena hai", fake, str(tmp_path / "x.db"), now=when)
    assert seen["now"] == when
