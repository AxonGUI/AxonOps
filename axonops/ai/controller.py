"""对话控制器：会话存 SQLite，AI 默认关，只有在设置里打开才允许发请求。"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any, cast

from axon import AxonController

from axonops.ai.providers import OpenAICompatibleProvider, Provider, ProviderError, ScriptedProvider
from axonops.paths import state_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id INTEGER NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _db() -> sqlite3.Connection:
    state_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(state_dir() / "axonops.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def provider() -> Provider:
    """按设置挑提供方；没开 AI 就抛错（调用方转成人话）。"""
    with _db() as conn:
        rows = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM ai_settings")}
    if rows.get("enabled") != "1":
        raise ProviderError("AI 还没打开：在 AI 页的开关里打开，并确认模型端点")
    mode = rows.get("mode", "scripted")
    if mode == "scripted":
        return ScriptedProvider()
    return OpenAICompatibleProvider(
        base_url=rows.get("base_url", ""),
        api_key=os.environ.get("AXONOPS_AI_KEY", rows.get("api_key", "")),
        model=rows.get("model", ""),
    )


def _history(conn: sqlite3.Connection, conversation_id: int) -> list[dict[str, str]]:
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,)
    )
    return [{"role": str(row["role"]), "content": str(row["content"])} for row in rows]


def _require(conversation_id: Any) -> int:
    try:
        return int(conversation_id)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"会话 id 不是整数：{conversation_id!r}") from exc


@AxonController(["*"], id="ai")
class AIController:
    """会话、消息、开关。**不执行工具**——工具由 M5 后半段的桥接层负责。"""

    def settings(self) -> dict[str, Any]:
        with _db() as conn:
            rows = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM ai_settings")}
        return {"enabled": rows.get("enabled") == "1", "mode": rows.get("mode", "scripted"),
                "model": rows.get("model", ""), "base_url": rows.get("base_url", "")}

    def configure(self, payload: str) -> dict[str, Any]:
        try:
            values = json.loads(payload) if payload else {}
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"设置不是合法 JSON：{exc}"}
        if not isinstance(values, dict):
            return {"ok": False, "error": "设置必须是对象"}
        allowed = {"enabled", "mode", "model", "base_url", "api_key"}
        with _db() as conn:
            for key, value in cast(dict[str, Any], values).items():
                if key not in allowed:
                    continue
                conn.execute(
                    "INSERT INTO ai_settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, "1" if value is True else "0" if value is False else str(value)),
                )
        return {"ok": True, **self.settings()}

    def conversations(self) -> list[dict[str, Any]]:
        with _db() as conn:
            rows = conn.execute("SELECT id, title FROM conversations ORDER BY id DESC").fetchall()
        return [{"id": int(row["id"]), "title": str(row["title"])} for row in rows]

    def create(self, title: str) -> dict[str, Any]:
        with _db() as conn:
            cursor = conn.execute(
                "INSERT INTO conversations(title, created) VALUES(?, ?)",
                (title or "新对话", time.time()),
            )
        return {"ok": True, "id": int(cursor.lastrowid or 0)}

    def messages(self, conversation_id: str) -> list[dict[str, Any]]:
        with _db() as conn:
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
                (_require(conversation_id),),
            ).fetchall()
        return [{"role": str(row["role"]), "content": str(row["content"])} for row in rows]

    def send(self, conversation_id: str, text: str) -> dict[str, Any]:
        cid = _require(conversation_id)
        body = (text or "").strip()
        if not body:
            return {"ok": False, "error": "空消息"}
        try:
            chosen = provider()
        except ProviderError as exc:
            return {"ok": False, "error": str(exc)}
        with _db() as conn:
            conn.execute(
                "INSERT INTO messages(conversation_id, role, content, created) VALUES(?, 'user', ?, ?)",
                (cid, body, time.time()),
            )
            history = _history(conn, cid)
        try:
            answer = chosen.complete(history)
        except ProviderError as exc:
            return {"ok": False, "error": str(exc)}
        with _db() as conn:
            conn.execute(
                "INSERT INTO messages(conversation_id, role, content, created) VALUES(?, 'assistant', ?, ?)",
                (cid, answer, time.time()),
            )
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id", (cid,)
            ).fetchall()
        return {"ok": True, "messages": [{"role": str(r["role"]), "content": str(r["content"])} for r in rows]}


AI = AIController()
