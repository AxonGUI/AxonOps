"""记录全文检索：SQLite FTS5 索引（索引可随时重建，记录文件才是真相）。

索引文件 `<state>/index.db`。只索引「标题 + 正文纯文本」，不索引 HTML 标签。
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..paths import state_dir
from . import store

_TAG = re.compile(r"<[^>]+>")


def _db_path() -> Path:
    path = state_dir() / "index.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path())
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5("
        "id UNINDEXED, title, body, tokenize='unicode61')"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS meta (id TEXT PRIMARY KEY, mtime REAL)")
    return conn


def plain_text(document: store.Document) -> str:
    """HTML → 纯文本（喂给 FTS5，也用在 snippet 上）。"""
    if document.html:
        text = html.unescape(_TAG.sub(" ", document.html))
    else:
        text = " ".join(block.text for block in document.blocks)
    return re.sub(r"\s+", " ", text).strip()


def _upsert(conn: sqlite3.Connection, document: store.Document, mtime: float) -> None:
    conn.execute("DELETE FROM docs WHERE id = ?", (document.id,))
    conn.execute(
        "INSERT INTO docs (id, title, body) VALUES (?, ?, ?)",
        (document.id, document.title, plain_text(document)),
    )
    conn.execute(
        "INSERT INTO meta (id, mtime) VALUES (?, ?) "
        "ON CONFLICT(id) DO UPDATE SET mtime = excluded.mtime",
        (document.id, mtime),
    )


def ensure_index() -> int:
    """把变化的记录同步进索引，返回重建条数。"""
    conn = _connect()
    try:
        known = {row[0]: row[1] for row in conn.execute("SELECT id, mtime FROM meta")}
        seen: set[str] = set()
        changed = 0
        for item in store.listing():
            path = Path(str(item["path"]))
            seen.add(str(item["id"]))
            mtime = path.stat().st_mtime
            if known.get(str(item["id"])) == mtime:
                continue
            try:
                document = store.load(path)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            _upsert(conn, document, mtime)
            changed += 1
        for gone in set(known) - seen:
            conn.execute("DELETE FROM docs WHERE id = ?", (gone,))
            conn.execute("DELETE FROM meta WHERE id = ?", (gone,))
        conn.commit()
        return changed
    finally:
        conn.close()


def _query(text: str) -> str:
    """把用户的输入变成 FTS5 查询：每个词前缀匹配，避免标点把语法打断。"""
    terms = [term for term in re.split(r"\s+", text.strip()) if term]
    if not terms:
        return ""
    return " AND ".join(f'"{term.replace(chr(34), chr(34) * 2)}"*' for term in terms)


def search(text: str, limit: int = 20) -> list[dict[str, Any]]:
    query = _query(text)
    if not query:
        return []
    ensure_index()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, title, snippet(docs, 2, '<mark>', '</mark>', '…', 12) "
            "FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT ?",
            (query, max(1, limit)),
        ).fetchall()
    except sqlite3.OperationalError:
        return []  # 语法错就当作没结果，不把异常抛到界面
    finally:
        conn.close()
    return [{"id": row[0], "title": row[1], "snippet": row[2]} for row in rows]
