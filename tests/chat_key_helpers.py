"""Swapping the chat keys inside one test, to stand for a key change in .env."""

import base64
import os
from types import SimpleNamespace

import pytest

from src.chat import crypto


def new_key() -> str:
    return base64.b64encode(os.urandom(32)).decode("ascii")


def use_keys(monkeypatch: pytest.MonkeyPatch, current: str, *old: str) -> None:
    """From here on, text is sealed with current and opened with current or old."""
    settings = SimpleNamespace(chat_encryption_key=current, old_keys=list(old))
    monkeypatch.setattr(crypto, "get_chat_settings", lambda: settings)
