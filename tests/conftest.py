import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest

from app.config import S


@pytest.fixture(autouse=True)
def _no_token(monkeypatch):
    monkeypatch.setattr(S, "app_token", "")