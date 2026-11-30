"""对话控制器：会话存 SQLite，AI 默认关，只有在设置里打开才允许发请求。"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any, cast

from axon import AxonController, AxonEvent

from axonops.ai.providers import (
    Completion,
    OpenAICompatibleProvider,
    Provider,
    ProviderError,
    ScriptedProvider,
    StreamEnd,
)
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
CREATE TABLE IF NOT EXISTS ai_tools (name TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ai_pending (
  id TEXT PRIMARY KEY, tool TEXT NOT NULL, risk TEXT NOT NULL,
  args TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
);
"""


def _web_name() -> str:
    """当前窗口名：事件要发给「发起这次对话的那一页」，不是全局广播。"""
    from ..terminal.runtime import web_name

    return web_name()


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


def _tool_enabled(name: str) -> bool:
    with _db() as conn:
        row = conn.execute("SELECT enabled FROM ai_tools WHERE name = ?", (name,)).fetchone()
    return bool(row and row["enabled"])


def _set_tool_flag(name: str, enabled: bool) -> dict[str, Any]:
    from axonops.ai.tools import TOOLS

    if name not in TOOLS:
        return {"ok": False, "error": f"没有这个工具：{name}"}
    with _db() as conn:
        conn.execute(
            "INSERT INTO ai_tools(name, enabled) VALUES(?, ?) "
            "ON CONFLICT(name) DO UPDATE SET enabled = excluded.enabled",
            (name, 1 if enabled else 0),
        )
    return {"ok": True, "name": name, "enabled": enabled}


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

    def tools(self) -> list[dict[str, Any]]:
        from axonops.ai.tools import TOOLS

        with _db() as conn:
            rows = {row["name"]: bool(row["enabled"]) for row in conn.execute("SELECT name, enabled FROM ai_tools")}
        return [
            {"name": spec.name, "risk": spec.risk, "description": spec.description,
             "enabled": rows.get(spec.name, False)}
            for spec in TOOLS.values()
        ]

    def set_tool(self, name: str, enabled: bool) -> dict[str, Any]:
        return _set_tool_flag(name, enabled)

    def propose(self, tool: str, args_json: str = "{}") -> dict[str, Any]:
        """白工具直接执行；红工具挂起等确认。两条都写审计。"""
        import uuid

        from axonops.ai.tools import TOOLS, audit

        spec = TOOLS.get(tool)
        if spec is None:
            return {"ok": False, "error": f"没有这个工具：{tool}"}
        if not _tool_enabled(tool):
            audit(tool, spec.risk, {}, "disabled")
            return {"ok": False, "error": f"工具 {tool} 没打开（在 AI 页逐个开关）"}
        try:
            values = json.loads(args_json or "{}")
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"参数不是合法 JSON：{exc}"}
        if not isinstance(values, dict):
            return {"ok": False, "error": "参数必须是对象"}
        payload = cast(dict[str, Any], values)
        if spec.risk == "dangerous":
            pending_id = uuid.uuid4().hex[:12]
            with _db() as conn:
                conn.execute(
                    "INSERT INTO ai_pending(id, tool, risk, args, created) VALUES(?,?,?,?,?)",
                    (pending_id, tool, spec.risk, json.dumps(payload, ensure_ascii=False), time.time()),
                )
            audit(tool, spec.risk, payload, "pending")
            return {"ok": True, "pending_id": pending_id, "tool": tool, "risk": spec.risk,
                    "summary": spec.description}
        try:
            result = spec.handler(payload)
        except Exception as exc:  # noqa: BLE001 - 工具失败要回到对话里，不能把工作台带崩
            audit(tool, spec.risk, payload, "error", {"error": str(exc)})
            return {"ok": False, "error": f"工具执行失败：{exc}"}
        audit(tool, spec.risk, payload, "ok", result)
        return {"ok": True, "executed": True, "result": result}

    def pending(self) -> list[dict[str, Any]]:
        with _db() as conn:
            rows = conn.execute(
                "SELECT id, tool, risk, args, created FROM ai_pending WHERE status = 'pending' ORDER BY created"
            ).fetchall()
        return [
            {"id": row["id"], "tool": row["tool"], "risk": row["risk"],
             "args": json.loads(row["args"]), "created": row["created"]}
            for row in rows
        ]

    def confirm(self, pending_id: str) -> dict[str, Any]:
        from axonops.ai.tools import TOOLS, audit

        with _db() as conn:
            row = conn.execute("SELECT * FROM ai_pending WHERE id = ?", (pending_id,)).fetchone()
        if row is None or row["status"] != "pending":
            return {"ok": False, "error": "没有这条待确认操作（可能已被确认或拒绝）"}
        spec = TOOLS.get(str(row["tool"]))
        if spec is None:
            return {"ok": False, "error": f"工具已不存在：{row['tool']}"}
        payload = cast(dict[str, Any], json.loads(row["args"]))
        try:
            result = spec.handler(payload)
        except Exception as exc:  # noqa: BLE001
            with _db() as conn:
                conn.execute("UPDATE ai_pending SET status = 'failed' WHERE id = ?", (pending_id,))
            audit(spec.name, spec.risk, payload, "error", {"error": str(exc)})
            return {"ok": False, "error": f"执行失败：{exc}"}
        with _db() as conn:
            conn.execute("UPDATE ai_pending SET status = 'done' WHERE id = ?", (pending_id,))
        audit(spec.name, spec.risk, payload, "confirmed", result)
        return {"ok": True, "executed": True, "result": result}

    def reject(self, pending_id: str) -> dict[str, Any]:
        from axonops.ai.tools import audit

        with _db() as conn:
            row = conn.execute("SELECT tool, risk, args FROM ai_pending WHERE id = ?", (pending_id,)).fetchone()
            if row is None:
                return {"ok": False, "error": "没有这条待确认操作"}
            conn.execute("UPDATE ai_pending SET status = 'rejected' WHERE id = ?", (pending_id,))
        audit(str(row["tool"]), str(row["risk"]), cast(dict[str, Any], json.loads(row["args"])), "rejected")
        return {"ok": True, "rejected": True}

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
        from axonops.ai.tools import TOOLS, tool_schemas

        # 流式：边收边把增量推给页面（`ai:chunk`），最后以 `StreamEnd` 的整段为准落库。
        # 没有 stream 实现的自定义 Provider 退回一次性 complete，行为不变。
        completion = Completion(text="")
        streamer = getattr(chosen, "stream", None)
        try:
            if callable(streamer):
                for item in streamer(history, tool_schemas()):
                    if isinstance(item, StreamEnd):
                        completion = item.completion
                    elif isinstance(item, str) and item:
                        AxonEvent.dispatch_js_event(
                            _web_name(), "ai:chunk", [{"conversation_id": cid, "text": item}]
                        )
            else:
                completion = chosen.complete(history, tools=tool_schemas())
        except ProviderError as exc:
            return {"ok": False, "error": str(exc)}
        # 模型请求的工具调用一律走 propose：白工具立即执行、红工具挂起等确认，
        # 两条都写审计。模型自己永远拿不到「直接执行」的通道。
        handled: list[dict[str, Any]] = []
        for call in completion.tool_calls:
            spec = TOOLS.get(call.name)
            if spec is None:
                handled.append({"tool": call.name, "error": "未知工具"})
                continue
            if not _tool_enabled(call.name):
                handled.append({"tool": call.name, "error": "工具没有打开"})
                continue
            result = self.propose(call.name, json.dumps(call.arguments, ensure_ascii=False))
            handled.append({"tool": call.name, **result})
        answer = completion.text or ("（模型请求了工具，等你确认）" if handled else "")
        with _db() as conn:
            conn.execute(
                "INSERT INTO messages(conversation_id, role, content, created) VALUES(?, 'assistant', ?, ?)",
                (cid, answer, time.time()),
            )
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id", (cid,)
            ).fetchall()
        return {
            "ok": True,
            "messages": [{"role": str(r["role"]), "content": str(r["content"])} for r in rows],
            "tool_calls": handled,
        }


AI = AIController()
