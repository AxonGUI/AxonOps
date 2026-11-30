"""连接档案的 SQLite 存储。

只存「怎么连」，不存密码——密码在 M1 后半段接 keyring，
现在连接时再问（或先支持 key / agent）。
"""

from __future__ import annotations

import json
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
    protocol    TEXT NOT NULL DEFAULT 'ssh',
    jump_ids    TEXT NOT NULL DEFAULT '[]',
    serial_config TEXT NOT NULL DEFAULT '{}',
    created     TEXT NOT NULL,
    updated     TEXT NOT NULL
);
"""

# 旧库升级：M1 之后加的列在这里补（ALTER TABLE 不支持 IF NOT EXISTS）。
MIGRATIONS = (
    ("protocol", "ALTER TABLE connections ADD COLUMN protocol TEXT NOT NULL DEFAULT 'ssh'"),
    ("jump_ids", "ALTER TABLE connections ADD COLUMN jump_ids TEXT NOT NULL DEFAULT '[]'"),
    ("serial_config", "ALTER TABLE connections ADD COLUMN serial_config TEXT NOT NULL DEFAULT '{}'"),
)

FIELDS = (
    "name", "host", "port", "username", "auth", "key_path", "known_hosts", "protocol",
    "jump_ids", "serial_config",
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _decode(row: dict[str, Any]) -> dict[str, Any]:
    """jump_ids 存的是 JSON 文本，读出来还原成列表——调用方不用关心存储细节。"""
    raw = row.get("jump_ids")
    if isinstance(raw, str):
        try:
            row["jump_ids"] = [int(item) for item in json.loads(raw)]
        except (ValueError, TypeError):
            row["jump_ids"] = []
    elif raw is None:
        row["jump_ids"] = []
    serial = row.get("serial_config")
    if isinstance(serial, str):
        try:
            parsed = json.loads(serial)
            row["serial_config"] = parsed if isinstance(parsed, dict) else {}
        except ValueError:
            row["serial_config"] = {}
    elif not isinstance(serial, dict):
        row["serial_config"] = {}
    return row


class ConnectionStore:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        have = {row["name"] for row in conn.execute("PRAGMA table_info(connections)")}
        for column, statement in MIGRATIONS:
            if column not in have:
                conn.execute(statement)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def list(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM connections ORDER BY name").fetchall()
        return [_decode(dict(row)) for row in rows]

    def get(self, conn_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM connections WHERE id = ?", (conn_id,)).fetchone()
        return _decode(dict(row)) if row else None

    def save(self, profile: dict[str, Any]) -> int:
        values: dict[str, Any] = {"port": 22, "username": "", "auth": "agent",
                                  "known_hosts": "strict", "key_path": None,
                                  "protocol": "ssh", "jump_ids": "[]", "serial_config": "{}"}
        values.update({key: profile.get(key) for key in FIELDS if profile.get(key) is not None})
        if isinstance(values.get("jump_ids"), (list, tuple)):
            values["jump_ids"] = json.dumps([int(item) for item in values["jump_ids"]])
        if isinstance(values.get("serial_config"), dict):
            values["serial_config"] = json.dumps(values["serial_config"], ensure_ascii=False)
        if not values.get("name") or not values.get("host"):
            raise ValueError("连接需要 name 与 host")
        now = _now()
        conn_id = profile.get("id")
        with self._connect() as conn:
            if conn_id:
                conn.execute(
                    "UPDATE connections SET name=?, host=?, port=?, username=?, auth=?,"
                    " key_path=?, known_hosts=?, protocol=?, jump_ids=?, serial_config=?,"
                    " updated=? WHERE id=?",
                    (
                        values["name"], values["host"], values["port"], values["username"],
                        values["auth"], values["key_path"], values["known_hosts"],
                        values["protocol"], values["jump_ids"], values["serial_config"],
                        now, conn_id,
                    ),
                )
                return int(conn_id)
            cursor = conn.execute(
                "INSERT INTO connections (name, host, port, username, auth, key_path,"
                " known_hosts, protocol, jump_ids, serial_config, created, updated)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    values["name"], values["host"], values["port"], values["username"],
                    values["auth"], values["key_path"], values["known_hosts"],
                    values["protocol"], values["jump_ids"], values["serial_config"],
                    now, now,
                ),
            )
            return int(cursor.lastrowid or 0)

    def delete(self, conn_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM connections WHERE id = ?", (conn_id,))
        return cursor.rowcount > 0
