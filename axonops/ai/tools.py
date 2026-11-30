"""AI 能用的工具：白的直接跑，红的必须人按确认键。

三条硬约束（docs/08-ai.md）：
1. 工具默认无权——`ai_tools.enabled` 里没有就是拒绝，不因为「模型想用」而开；
2. 危险工具（会连设备、会跑脚本）必须经过 `propose → confirm`，确认门不合并进聊天；
3. 每一次调用都进 `ai_audit`，包括被拒绝的。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from axonops.paths import state_dir

Risk = str  # "safe" | "dangerous"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    risk: Risk
    description: str
    handler: Callable[[dict[str, Any]], Any]


def _record_search(args: dict[str, Any]) -> Any:
    from axonops.record.search import search

    return search(str(args.get("query", "")), limit=10)


def _record_append(args: dict[str, Any]) -> Any:
    from axonops.record import store as record_store

    text = str(args.get("text", "")).strip()
    if not text:
        raise ValueError("text 不能为空")
    document = record_store.new(str(args.get("title", "AI 记录")))
    document.html = f"<p>{text}</p>"
    record_store.save(document, record_store.path_for(document.id))
    return {"doc_id": document.id, "title": document.title, "text_chars": len(text)}


def _device_list(args: dict[str, Any]) -> Any:
    from axonops.connections.controller import store

    return [{"id": item["id"], "name": item["name"], "host": item["host"]} for item in store().list()]


def _conn_open(args: dict[str, Any]) -> Any:
    from axonops.connections.controller import ConnectionController

    return ConnectionController().open_ssh(
        int(args.get("conn_id", 0)), str(args.get("session", "ai")), password=args.get("password") or None
    )


def _script_run(args: dict[str, Any]) -> Any:
    from axonops.testing.runner import runner

    params = args.get("params") or {}
    return runner.run(str(args.get("script", "")), params if isinstance(params, dict) else {})


TOOLS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in (
        ToolSpec("record.search", "safe", "在记录里做全文检索", _record_search),
        ToolSpec("record.append", "safe", "新建一条记录，写入给定文本", _record_append),
        ToolSpec("device.list", "safe", "列出已保存的设备连接", _device_list),
        ToolSpec("conn.open", "dangerous", "打开一条 SSH 会话（会连到设备）", _conn_open),
        ToolSpec("script.run", "dangerous", "在子进程里跑一个 pytest 脚本", _script_run),
    )
}


def audit(tool: str, risk: str, args: dict[str, Any], outcome: str, result: Any = None) -> None:
    import sqlite3

    path = state_dir() / "axonops.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS ai_audit ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, tool TEXT NOT NULL, "
            "risk TEXT NOT NULL, args TEXT NOT NULL, outcome TEXT NOT NULL, result TEXT)"
        )
        conn.execute(
            "INSERT INTO ai_audit(ts, tool, risk, args, outcome, result) VALUES(?,?,?,?,?,?)",
            (
                time.time(),
                tool,
                risk,
                json.dumps(args, ensure_ascii=False),
                outcome,
                None if result is None else json.dumps(result, ensure_ascii=False)[:4000],
            ),
        )


def tool_schemas() -> list[dict[str, object]]:
    """把工具表转成 OpenAI 兼容的 tools 数组。

    参数声明是给模型的"提示"，不是校验：真正的参数校验在执行时做，
    因为模型完全可能编出 schema 里没有的字段。
    """
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": f"[{spec.risk}] {spec.description}",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": True},
            },
        }
        for spec in TOOLS.values()
    ]
