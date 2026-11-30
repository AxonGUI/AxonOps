"""工具白名单、危险工具确认门、审计落库。"""

from __future__ import annotations

import importlib
import json
import os
import sqlite3
import tempfile

import pytest

os.environ.setdefault("AXONOPS_HOME", tempfile.mkdtemp(prefix="axonops-tools-"))


@pytest.fixture()
def ai(tmp_path, monkeypatch):
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    from axonops.ai import controller as module

    importlib.reload(module)
    return module.AIController()


def _audit(home) -> list[tuple[str, str]]:
    with sqlite3.connect(home / "axonops.db") as conn:
        return [(row[0], row[1]) for row in conn.execute("SELECT tool, outcome FROM ai_audit ORDER BY id")]


def test_disabled_tool_is_refused_and_audited(ai, tmp_path) -> None:
    result = ai.propose("device.list")
    assert result["ok"] is False and "没打开" in result["error"]
    assert ("device.list", "disabled") in _audit(tmp_path)


def test_safe_tool_runs_immediately(ai, tmp_path) -> None:
    ai.set_tool("device.list", True)
    result = ai.propose("device.list")
    assert result["ok"] is True and result["executed"] is True
    assert result["result"] == []
    assert ("device.list", "ok") in _audit(tmp_path)


def test_dangerous_tool_waits_for_confirm(ai, tmp_path) -> None:
    ai.set_tool("script.run", True)
    proposed = ai.propose("script.run", json.dumps({"script": "nope"}))
    assert proposed["ok"] is True and proposed["pending_id"]
    assert ai.pending()[0]["tool"] == "script.run"
    assert ("script.run", "pending") in _audit(tmp_path)

    rejected = ai.reject(proposed["pending_id"])
    assert rejected["ok"] is True
    assert ("script.run", "rejected") in _audit(tmp_path)
    assert ai.pending() == []


def test_confirm_executes_and_records(ai, tmp_path) -> None:
    ai.set_tool("record.append", True)
    proposed = ai.propose("record.append", json.dumps({"text": "来自 AI 的一段话"}))
    assert proposed["ok"] is True and proposed["executed"] is True
    doc_id = proposed["result"]["doc_id"]
    reopened = ai.messages("0")  # 不存在的会话返回空，只确认不炸
    assert reopened == []
    assert any(path.startswith(doc_id) for path in [p.name for p in (tmp_path / "records").iterdir()])


def test_confirm_twice_is_refused(ai) -> None:
    ai.set_tool("script.run", True)
    pending_id = ai.propose("script.run", json.dumps({"script": "nope"}))["pending_id"]
    ai.reject(pending_id)
    again = ai.confirm(pending_id)
    assert again["ok"] is False
