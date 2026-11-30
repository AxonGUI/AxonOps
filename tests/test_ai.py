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


def test_model_tool_call_goes_through_confirm_gate(controller) -> None:
    """模型说「我要用工具」也只是提议：白工具执行、红工具挂起，都要留审计。"""
    controller.configure('{"enabled": true, "mode": "scripted"}')
    controller.set_tool("record.search", True)
    controller.set_tool("conn.open", True)
    conversation = controller.create("t")
    cid = str(conversation["id"])
    result = controller.send(cid, 'USE_TOOL record.search {"query": "boom"}')
    assert result["ok"] is True
    assert result["tool_calls"][0]["tool"] == "record.search"
    assert result["tool_calls"][0].get("ok") is True

    result = controller.send(cid, 'USE_TOOL conn.open {"conn_id": 1}')
    assert result["tool_calls"][0]["tool"] == "conn.open"
    pending_id = result["tool_calls"][0].get("pending_id")
    assert pending_id, result
    assert [item["id"] for item in controller.pending()] == [pending_id]
    assert controller.reject(str(pending_id))["ok"] is True
