"""AI 默认关、开了之后 scripted 能回话、设置能落库。"""

from __future__ import annotations

import os
import tempfile

import pytest

os.environ.setdefault("AXONOPS_HOME", tempfile.mkdtemp(prefix="axonops-ai-"))


@pytest.fixture()
def controller(tmp_path, monkeypatch):
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    import importlib

    from axonops.ai import controller as module

    importlib.reload(module)
    return module.AIController()


def test_ai_is_off_by_default(controller) -> None:
    assert controller.settings()["enabled"] is False
    conversation = controller.create("t")
    result = controller.send(str(conversation["id"]), "hello")
    assert result["ok"] is False
    assert "还没打开" in result["error"]


def test_scripted_reply_is_persisted(controller) -> None:
    controller.configure('{"enabled": true, "mode": "scripted"}')
    conversation = controller.create("t")
    cid = str(conversation["id"])
    result = controller.send(cid, "ping")
    assert result["ok"] is True
    messages = controller.messages(cid)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert "（scripted）收到：ping" in messages[1]["content"]


def test_bad_settings_json_is_rejected(controller) -> None:
    assert controller.configure("{nope")["ok"] is False


def test_empty_message_is_rejected(controller) -> None:
    controller.configure('{"enabled": true, "mode": "scripted"}')
    cid = str(controller.create("t")["id"])
    assert controller.send(cid, "   ")["ok"] is False
