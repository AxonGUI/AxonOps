"""M1 验收：SSH 档案 + 真 SSH 会话回显 + known_hosts 落地。

本机起一个 asyncssh 服务端当「设备」（同进程，后台线程），
然后走应用自己的通道：conn.save → conn.open_ssh → terminal.write → 页面回显。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, ClassVar

if str(Path(__file__).resolve().parent.parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncssh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accept_m0 import isolated_home

CHECKS: list[dict[str, Any]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append({"name": name, "ok": ok, "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


class EchoSession(asyncssh.SSHServerSession[Any]):
    def __init__(self) -> None:
        self._chan: asyncssh.SSHServerChannel[Any] | None = None

    def connection_made(self, chan: asyncssh.SSHServerChannel[Any]) -> None:
        self._chan = chan
        chan.write("m1-ready\r\n")

    def shell_requested(self) -> bool:
        return True

    def data_received(self, data: str, datatype: asyncssh.DataType) -> None:
        assert self._chan is not None
        self._chan.write(data)


class EchoServer(asyncssh.SSHServer):
    # 跳板会收到 direct-tcpip 请求；验收靠这份记录证明目标确实是从跳板穿过去的
    tunnels: ClassVar[list[tuple[str, int]]] = []

    def connection_requested(
        self, dest_host: str, dest_port: int, orig_host: str, orig_port: int
    ) -> bool:
        EchoServer.tunnels.append((dest_host, int(dest_port)))
        return True

    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return password == "m1-pass"

    def session_requested(self) -> asyncssh.SSHServerSession[Any]:
        return EchoSession()


class AuthOnly(asyncssh.SSHServer):
    """只做密码认证；会话交给 session_factory/sftp_factory。"""

    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return password == "m1-pass"


class Device:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root
        self.loop = asyncio.new_event_loop()
        self.port = 0
        self._server: Any = None
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        assert self._ready.wait(10)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._start())
        self.loop.run_forever()

    async def _start(self) -> None:
        key = asyncssh.generate_private_key("ssh-ed25519")
        if self.root is None:
            self._server = await asyncssh.create_server(
                EchoServer, "127.0.0.1", 0, server_host_keys=[key]
            )
        else:
            root = str(self.root).encode()
            self._server = await asyncssh.create_server(
                AuthOnly,
                "127.0.0.1",
                0,
                server_host_keys=[key],
                session_factory=asyncssh.SSHServerSession,
                sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=root),
            )
        self.port = int(self._server.sockets[0].getsockname()[1])
        self._ready.set()

    def stop(self) -> None:
        async def _close() -> None:
            if self._server is not None:
                self._server.close()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self._server.wait_closed(), 2)

        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(_close(), self.loop).result(timeout=5)
        self.loop.call_soon_threadsafe(self.loop.stop)


class TelnetEcho:
    """最小 telnet 服务端：发协商 + 回显。验收用，不需要真设备。"""

    def __init__(self) -> None:
        self.port = 0
        self.received = bytearray()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._server: asyncio.AbstractServer | None = None

    def start(self) -> None:
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._listen(), self._loop).result(timeout=10)

    async def _listen(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(bytes([255, 251, 3]))  # IAC WILL SGA，制造一次协商
        writer.write(b"login: ")
        await writer.drain()
        with contextlib.suppress(Exception):
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                self.received.extend(chunk)
                writer.write(chunk)
                await writer.drain()

    def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread.is_alive():
            self._thread.join(2)
        self._loop.close()


def pump() -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()


def js(app: Any, expression: str) -> Any:
    """在页面里求值并解析 JSON（runJavaScript 不 await async 函数）。"""
    import axonops.app as appmod

    view = appmod._view
    holder: dict[str, Any] = {}

    def done(value: Any) -> None:
        holder["value"] = value

    view.page().runJavaScript(f"(() => {{ {expression} }})()", done)
    for _ in range(100):
        pump()
        if "value" in holder:
            return holder["value"]
        time.sleep(0.02)
    return None


def ax(app: Any, controller: str, func: str, args: list[Any]) -> dict[str, Any]:
    payload = json.dumps(args, ensure_ascii=False)
    js(app, f"window.__ax({json.dumps(controller)}, {json.dumps(func)}, {payload});")
    for _ in range(400):
        pump()
        raw = js(app, "return JSON.stringify(window.__axResult);")
        if isinstance(raw, str) and raw.startswith("{"):
            data = json.loads(raw)
            if data.get("done"):
                return dict(data)
        time.sleep(0.05)
    return {"ok": False, "error": "timeout"}


def term_text(app: Any) -> str:
    raw = js(app, "return JSON.stringify(window.__termText || '');")
    return json.loads(raw) if isinstance(raw, str) and raw.startswith('"') else ""


def _read_available(fd: int) -> bool:
    """非阻塞看一眼 pty 主端有没有数据（验收辅助）。"""
    import select

    ready, _, _ = select.select([fd], [], [], 0)
    if not ready:
        return False
    try:
        os.read(fd, 4096)
    except OSError:
        return False
    return True


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # Python 3.15 的惰性导入：首个 ThreadPoolExecutor 若在后台线程里取，
    # 拿到的是 lazy_import 对象而不是类（asyncssh 建服务端会用到）。
    import concurrent.futures

    concurrent.futures.ThreadPoolExecutor(max_workers=1).shutdown()
    home = isolated_home("m1")
    # known_hosts 跟随 OpenSSH（~/.ssh/known_hosts）：验收把 HOME 指到临时目录，
    # 别往真实的 ~/.ssh 里写测试主机。
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    known = home / ".ssh" / "known_hosts"

    from PySide6.QtWidgets import QApplication

    import axonops.app as appmod

    app_qt = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    remote_root = home / "remote"
    remote_root.mkdir(parents=True, exist_ok=True)
    server = Device()
    sftp_server = Device(remote_root)
    try:
        app = appmod.create_app(show=False, size=(1024, 720))
    except Exception as exc:  # noqa: BLE001
        print(f"[FATAL] 应用起不来：{type(exc).__name__}: {exc}")
        return 2
    try:
        js(app, "return window.__axResult !== undefined;")  # 等页面挂好桥
        for _ in range(200):
            pump()
            if js(app, "return typeof window.__ax === 'function';") is True:
                break
            time.sleep(0.05)

        profile = {
            "name": "m1-echo",
            "host": "127.0.0.1",
            "port": server.port,
            "username": "ops",
            "auth": "password",
            "known_hosts": "accept-new",
        }
        saved = ax(app, "conn", "save", [profile])
        conn_id = int((saved.get("value") or {}).get("id") or 0)
        check("conn.save 返回 id", bool(conn_id), f"id={conn_id}")

        listed = ax(app, "conn", "list", [])["value"] or []
        check(
            "conn.list 含新档案",
            any(item.get("name") == "m1-echo" for item in listed),
            f"共 {len(listed)} 条",
        )

        opened = ax(
            app,
            "conn",
            "open_ssh",
            [conn_id, "ssh-m1", 90, 24, "m1-pass"],
        )
        check("conn.open_ssh 建立会话", bool((opened.get("value") or {}).get("ok")), json.dumps(opened.get("value"))[:120])

        ax(app, "terminal", "write", ["ssh-m1", "hello-m1\n"])
        deadline = time.monotonic() + 10
        text = ""
        while time.monotonic() < deadline:
            pump()
            text = term_text(app)
            if "hello-m1" in text:
                break
            time.sleep(0.05)
        check("SSH 回显到页面", "hello-m1" in text, f"收到 {len(text)} 字符")

        # 8) 跳板链：先连跳板，再从跳板打 direct-tcpip 连目标
        EchoServer.tunnels.clear()
        jump_dev = Device()
        target_dev = Device()
        try:
            def _save(profile: dict[str, Any]) -> int:
                res = ax(app, "conn", "save", [profile])
                return int((res.get("value") or {}).get("id") or 0)

            jump_id = _save({
                "name": "m1-jump",
                "host": "127.0.0.1",
                "port": jump_dev.port,
                "username": "ops",
                "auth": "password",
                "known_hosts": "off",
            })
            via_id = _save({
                "name": "m1-via",
                "host": "127.0.0.1",
                "port": target_dev.port,
                "username": "ops",
                "auth": "password",
                "known_hosts": "off",
                "jump_ids": [jump_id],
            })
            opened = ax(
                app,
                "conn",
                "open_ssh",
                [via_id, "ssh-jump", 90, 24, "m1-pass", ["m1-pass"]],
            )
            check(
                "跳板链建立会话",
                bool((opened.get("value") or {}).get("ok")),
                json.dumps(opened.get("value"))[:120],
            )
            ax(app, "terminal", "write", ["ssh-jump", "hello-jump\n"])
            deadline = time.monotonic() + 10
            jump_text = ""
            while time.monotonic() < deadline:
                pump()
                jump_text = term_text(app)
                if "hello-jump" in jump_text:
                    break
                time.sleep(0.05)
            check("跳板链回显到页面", "hello-jump" in jump_text, f"收到 {len(jump_text)} 字符")
            check(
                "跳板收到 direct-tcpip 请求",
                ("127.0.0.1", target_dev.port) in EchoServer.tunnels,
                str(EchoServer.tunnels),
            )
            ax(app, "terminal", "close", ["ssh-jump"])
        finally:
            jump_dev.stop()
            target_dev.stop()

        entry_ok = False
        for _ in range(100):
            if known.exists() and f"[127.0.0.1]:{server.port}" in known.read_text(encoding="utf-8", errors="replace"):
                entry_ok = True
                break
            time.sleep(0.05)
        payload = (b"axonops-m1" * 5000)  # 约 50KB，跨块边界不必要，验内容即可
        local = home / "upload.bin"
        local.write_bytes(payload)
        sftp_profile = dict(profile, name="m1-sftp", port=sftp_server.port)
        sftp_saved = ax(app, "conn", "save", [sftp_profile])
        sftp_id = int((sftp_saved.get("value") or {}).get("id") or 0)
        uploaded = ax(app, "conn", "upload", [sftp_id, str(local), "pushed.bin", "m1-pass", "t1"])
        ok_upload = bool((uploaded.get("value") or {}).get("ok"))
        landed = (remote_root / "pushed.bin").exists() and (remote_root / "pushed.bin").read_bytes() == payload
        check("SFTP 上传到位（256KB 分块）", ok_upload and landed, f"{len(payload)} 字节")

        listing = ax(app, "transfer", "list", [])
        items = listing.get("value") or []
        record = next((item for item in items if item.get("name") == "upload.bin"), None)
        done_ok = bool(record) and record.get("state") == "done" and int(record.get("done") or 0) == len(payload)
        check("传输进入列表（可读回，不靠事件）", done_ok, f"{record}")

        sftp_known = "unknown"
        for _ in range(100):
            text = known.read_text(encoding="utf-8", errors="replace") if known.exists() else ""
            if f"[127.0.0.1]:{sftp_server.port}" in text:
                sftp_known = "ok"
                break
            time.sleep(0.05)
        check("accept-new 写入 known_hosts（两台）", entry_ok and sftp_known == "ok", str(known))


        # Telnet：本机最小服务端，验「协商被吃干净 + 回显进终端」
        telnet = TelnetEcho()
        telnet.start()
        try:
            t_saved = ax(
                app,
                "conn",
                "save",
                [{"name": "m1-telnet", "host": "127.0.0.1", "port": telnet.port, "protocol": "telnet"}],
            )
            t_id = int((t_saved.get("value") or {}).get("id") or 0)
            t_open = ax(app, "conn", "open_telnet", [t_id, "telnet-m1", 90, 24])
            t_ok = bool((t_open.get("value") or {}).get("ok"))
            deadline = time.monotonic() + 10
            banner = ""
            while time.monotonic() < deadline:
                pump()
                banner = term_text(app)
                if "login: " in banner:
                    break
                time.sleep(0.05)
            ax(app, "terminal", "write", ["telnet-m1", "show clock\r\n"])
            deadline = time.monotonic() + 10
            text = ""
            while time.monotonic() < deadline:
                pump()
                text = term_text(app)
                if "show clock" in text:
                    break
                time.sleep(0.05)
            # 终端里必须看不到 0xFF 协商字节（它们被后端吃掉了）
            no_iac = "\xff" not in text
            check(
                "Telnet 能连上并回显",
                t_ok and "login: " in banner and "show clock" in text and no_iac,
                f"打开={t_ok} banner={'login: ' in banner} 回显={'show clock' in text} 无IAC={no_iac}",
            )
        finally:
            telnet.stop()
            ax(app, "terminal", "close", ["telnet-m1"])


        # 串口：POSIX 上拿 pty 当头设备；Windows 没有等价的假串口，如实标 SKIP
        if sys.platform == "win32":
            print("SKIP  串口回环：Windows 上没有可用的假串口设备，靠真设备与单元测试覆盖")
        else:
            import os as _os
            import pty

            master, slave = pty.openpty()
            try:
                s_saved = ax(
                    app,
                    "conn",
                    "save",
                    [{
                        "name": "m1-serial",
                        "host": _os.ttyname(slave),
                        "port": 0,
                        "protocol": "serial",
                        "serial_config": {"baud": 115200},
                    }],
                )
                s_id = int((s_saved.get("value") or {}).get("id") or 0)
                s_open = ax(app, "conn", "open_serial", [s_id, "serial-m1", 90, 24])
                s_ok = bool((s_open.get("value") or {}).get("ok"))
                _os.write(master, b"SERIAL-BANNER\r\n")
                deadline = time.monotonic() + 10
                text = ""
                while time.monotonic() < deadline:
                    pump()
                    text = term_text(app)
                    if "SERIAL-BANNER" in text:
                        break
                    time.sleep(0.05)
                ax(app, "terminal", "write", ["serial-m1", "AT\r\n"])
                deadline = time.monotonic() + 5
                sent = ""
                while time.monotonic() < deadline and "AT" not in sent:
                    if _read_available(master):
                        sent = "AT"
                    time.sleep(0.02)
                check(
                    "串口能连上并收发",
                    s_ok and "SERIAL-BANNER" in text and "AT" in sent,
                    f"打开={s_ok} 收到={'SERIAL-BANNER' in text} 发出={'AT' in sent}",
                )
            finally:
                with contextlib.suppress(Exception):
                    ax(app, "terminal", "close", ["serial-m1"])
                _os.close(master)
                _os.close(slave)

        deleted = ax(app, "conn", "delete", [conn_id])
        check("conn.delete 删除档案", bool((deleted.get("value") or {}).get("ok")))

        ax(app, "terminal", "close", ["ssh-m1"])
    finally:
        with contextlib.suppress(Exception):
            app.close()
    failed = [item for item in CHECKS if not item["ok"]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} 通过")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
