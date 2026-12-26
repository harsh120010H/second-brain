import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient

from app import stt
from app.config import S
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "db_path", str(tmp_path / "api.db"))
    monkeypatch.setattr(S, "use_mock", True)
    return TestClient(app)


def test_audio_pipeline(client, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda *a, **k: "jeans leni hai")
    r = client.post("/voice/audio", files={"file": ("v.webm", b"x" * 3000, "audio/webm")})
    assert r.status_code == 200 and r.json()["transcript"] == "jeans leni hai"
    assert client.get("/inbox").json()[0]["text"] == "jeans leni hai"


def test_silence_and_tiny_audio_rejected(client, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda *a, **k: "")
    assert client.post("/voice/audio", files={"file": ("v.webm", b"x" * 3000, "audio/webm")}).status_code == 422
    assert client.post("/voice/audio", files={"file": ("v.webm", b"x" * 10, "audio/webm")}).status_code == 422


def test_stt_failure_is_502(client, monkeypatch):
    def boom(*a, **k):
        raise stt.STTError("HTTP 401")
    monkeypatch.setattr(stt, "transcribe", boom)
    assert client.post("/voice/audio", files={"file": ("v.webm", b"x" * 3000, "audio/webm")}).status_code == 502


def test_undo_endpoint(client):
    b = client.post("/voice", json={"transcript": "doodh lena hai"}).json()["batch_id"]
    assert client.post(f"/undo?batch_id={b}").status_code == 200
    assert client.get("/inbox").json() == []


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Second Brain" in r.text
