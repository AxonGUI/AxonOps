"""连接控制器：前端管档案、开 SSH 会话。

密码不落库：这里接一个可选的 password 参数（MVP），M1 后半段换 keyring。
"""

from __future__ import annotations

import builtins
import os
from typing import Any

from axon import AxonController

from .. import secrets
from ..serial.session import SerialBackend
from ..ssh.session import SshBackend
from ..ssh.sftp import SshSftp
from ..telnet.session import TelnetBackend
from ..terminal.runtime import service, web_name
from ..transfers import transfers
from .store import ConnectionStore

_store: ConnectionStore | None = None


def store() -> ConnectionStore:
    global _store
    if _store is None:
        _store = ConnectionStore()
    return _store


@AxonController("*", id="conn")
class ConnectionController:
    def list(self) -> list[dict[str, Any]]:
        return store().list()

    def save(self, profile: dict[str, Any]) -> dict[str, Any]:
        try:
            conn_id = store().save(profile)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        password = profile.get("password")
        stored = False
        if isinstance(password, str) and password:
            stored = secrets.save_password(int(conn_id), password)
        return {"ok": True, "id": conn_id, "stored": stored}

    def delete(self, conn_id: int) -> dict[str, Any]:
        return {"ok": store().delete(int(conn_id))}

    def open_ssh(
        self,
        conn_id: int,
        session: str,
        cols: int = 100,
        rows: int = 30,
        password: str | None = None,
        jump_passwords: builtins.list[str] | None = None,
    ) -> dict[str, Any]:
        profile = store().get(int(conn_id))
        if profile is None:
            return {"ok": False, "error": f"连接 {conn_id} 不存在"}
        if password is None:
            password = secrets.load_password(int(conn_id))
        if password is None and str(profile["auth"]) == "password":
            return {
                "ok": False,
                "error": "这条连接用密码认证，但密码不在钥匙串里：请重新输入一次",
            }
        jumps: builtins.list[dict[str, Any]] = []
        supplied: builtins.list[str] = builtins.list(jump_passwords or [])
        for index, jump_id in enumerate(profile.get("jump_ids") or []):
            hop = store().get(int(jump_id))
            if hop is None:
                return {"ok": False, "error": f"跳板连接 {jump_id} 不存在"}
            # 跳板密码优先用本次调用给的（界面里刚输入），其次钥匙串
            hop_password = supplied[index] if index < len(supplied) else None
            if hop_password is None:
                hop_password = secrets.load_password(int(jump_id))
            jumps.append({**hop, "password": hop_password})
        try:
            backend = SshBackend(
                host=str(profile["host"]),
                port=int(profile["port"] or 22),
                username=str(profile["username"] or ""),
                password=password,
                key_path=profile.get("key_path") or None,
                known_hosts=str(profile["known_hosts"] or "strict"),
                cols=int(cols),
                rows=int(rows),
                jumps=jumps,
            )
            backend.start_shell()
        except Exception as exc:  # noqa: BLE001 - 连不上要把原因原样给用户
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        service().open(session, int(cols), int(rows), backend=backend)
        return {"ok": True, "session": session, "name": profile["name"]}

    def open_telnet(
        self, conn_id: int, session: str, cols: int = 100, rows: int = 30
    ) -> dict[str, Any]:
        """Telnet 设备：没有认证，连上就是登录提示符。"""
        profile = store().get(int(conn_id))
        if profile is None:
            return {"ok": False, "error": f"连接 {conn_id} 不存在"}
        try:
            backend = TelnetBackend(
                host=str(profile["host"]),
                port=int(profile["port"] or 23),
                cols=int(cols),
                rows=int(rows),
            )
        except Exception as exc:  # noqa: BLE001 - 连不上要把原因原样给用户
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        service().open(session, int(cols), int(rows), backend)
        return {"ok": True, "session": session}

    def open_serial(
        self, conn_id: int, session: str, cols: int = 100, rows: int = 30
    ) -> dict[str, Any]:
        """串口设备：连上就是字节流，没有登录提示符。"""
        profile = store().get(int(conn_id))
        if profile is None:
            return {"ok": False, "error": f"连接 {conn_id} 不存在"}
        config = profile.get("serial_config") or {}
        if not isinstance(config, dict):
            config = {}
        try:
            backend = SerialBackend(
                device=str(profile["host"]),
                baudrate=int(config.get("baud", 115200)),
                bytesize=int(config.get("bytesize", 8)),
                parity=str(config.get("parity", "none")),
                stopbits=float(config.get("stopbits", 1.0)),
                cols=int(cols),
                rows=int(rows),
            )
        except Exception as exc:  # noqa: BLE001 - 打不开要把原因原样给用户
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        service().open(session, int(cols), int(rows), backend)
        return {"ok": True, "session": session}

    def upload(
        self,
        conn_id: int,
        local: str,
        remote: str,
        password: str | None = None,
        session: str = "",
    ) -> dict[str, Any]:
        """单文件上传（256KB 分块、断点续传）。进度事件留给 M2 的传输视图消费。"""
        profile = store().get(int(conn_id))
        if profile is None:
            return {"ok": False, "error": f"连接 {conn_id} 不存在"}
        backend: SshBackend | None = None
        item = transfers().start(str(local).replace("\\", "/").rsplit("/", 1)[-1], "upload", 0)
        try:
            backend = SshBackend(
                host=str(profile["host"]),
                port=int(profile["port"] or 22),
                username=str(profile["username"] or ""),
                password=password,
                key_path=profile.get("key_path") or None,
                known_hosts=str(profile["known_hosts"] or "strict"),
            )
            sftp = SshSftp(backend)
            item.total = int(os.path.getsize(local))
            result = sftp.upload(
                local,
                remote,
                progress=lambda done, total: self._progress(session, done, total, item),
            )
            sftp.close()
            transfers().finish(item)
            return {"ok": True, **result}
        except Exception as exc:  # noqa: BLE001
            transfers().finish(item, error=f"{type(exc).__name__}: {exc}")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        finally:
            if backend is not None:
                backend.close()

    def _progress(self, session: str, done: int, total: int, item: Any = None) -> None:
        if item is not None:
            transfers().progress(item, done)
        if not session:
            return
        from axon import AxonEvent


        AxonEvent.dispatch_js_event(
            web_name(), "transfer:progress", [session, done, total]
        )
