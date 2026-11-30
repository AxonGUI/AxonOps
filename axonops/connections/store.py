"""连接档案的 SQLite 存储。

只存「怎么连」，不存密码——密码在 M1 后半段接 keyring，
现在连接时再问（或先支持 key / agent）。
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..paths import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS connections (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    host        TEXT NOT NULL,
    port        INTEGER NOT NULL DEFAULT 22,
    username    TEXT NOT NULL DEFAULT '',
    auth        TEXT NOT NULL DEFAULT 'agent',
    key_path    TEXT,
    known_hosts TEXT NOT NULL DEFAULT 'strict',
    created     TEXT NOT NULL,
    updated     TEXT NOT NULL
);
"""

FIELDS = ("name", "host", "port", "username", "auth", "key_path", "known_hosts")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ConnectionStore:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def list(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM connections ORDER BY name").fetchall()
        return [dict(row) for row in rows]

    def get(self, conn_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM connections WHERE id = ?", (conn_id,)).fetchone()
        return dict(row) if row else None

    def save(self, profile: dict[str, Any]) -> int:
        values = {"port": 22, "auth": "agent", "known_hosts": "strict", "key_path": None}
        values.update({key: profile.get(key) for key in FIELDS if profile.get(key) is not None})
        if not values.get("name") or not values.get("host"):
            raise ValueError("连接需要 name 与 host")
        now = _now()
        conn_id = profile.get("id")
        with self._connect() as conn:
            if conn_id:
                conn.execute(
                    "UPDATE connections SET name=?, host=?, port=?, username=?, auth=?,"
                    " key_path=?, known_hosts=?, updated=? WHERE id=?",
                    (
                        values["name"], values["host"], values["port"], values["username"],
                        values["auth"], values["key_path"], values["known_hosts"], now, conn_id,
                    ),
                )
                return int(conn_id)
            cursor = conn.execute(
                "INSERT INTO connections (name, host, port, username, auth, key_path,"
                " known_hosts, created, updated) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    values["name"], values["host"], values["port"], values["username"],
                    values["auth"], values["key_path"], values["known_hosts"], now, now,
                ),
            )
            return int(cursor.lastrowid or 0)

    def delete(self, conn_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM connections WHERE id = ?", (conn_id,))
        return cursor.rowcount > 0
