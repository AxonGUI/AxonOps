"""SSH 终端后端：asyncssh 在独立线程的事件循环里跑，对外仍是同步的 Backend。

为什么这么绕：终端服务的读线程是同步阻塞的，而 asyncssh 全是协程。
所以这里起一个专用事件循环线程，读由后台协程搬进 `queue.Queue`，
写/改窗口大小用 `call_soon_threadsafe` 投递——两边都不互相阻塞。
"""

from __future__ import annotations

import asyncio
import contextlib
import queue
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import asyncssh

# 导入期就在主线程把 concurrent.futures 钉死（见 _warm_executor 的注释）。
# 用 from-import 才能强制解析出真模块：3.15 上 `concurrent.futures` 本身可能是懒加载代理。
with contextlib.suppress(Exception):
    ThreadPoolExecutor(max_workers=1).shutdown(wait=False)

_EXECUTOR_WARMED = False


def _warm_executor() -> None:
    """Python 3.15 的惰性导入坑：`ThreadPoolExecutor` 若第一次在后台线程里被取到，
    拿到的是 lazy_import 对象而不是类（asyncssh 建连接时就在后台线程里用）。
    在主线程先建一个再关掉，把模块钉死。"""
    global _EXECUTOR_WARMED
    if _EXECUTOR_WARMED:
        return
    _EXECUTOR_WARMED = True
    ThreadPoolExecutor(max_workers=1).shutdown(wait=False)

from ..terminal.backend import Backend

KNOWN_HOSTS_MODES = ("strict", "accept-new", "off")
_EOF = object()


def known_hosts_path() -> Path:
    """默认 known_hosts：跟随 OpenSSH（Windows 上取 %USERPROFILE%\\.ssh）。"""
    return Path.home() / ".ssh" / "known_hosts"


def _host_entry(host: str, port: int) -> str:
    """OpenSSH 的写法：非 22 端口写成 [host]:port。"""
    return host if port == 22 else f"[{host}]:{port}"


def _remember_host(path: Path, entry: str, key: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{entry} {key.export_public_key().decode().strip()}\n")


class SshBackend(Backend):
    """一条 SSH 连接 + 一个 shell 通道，当成 Backend 用。

    连接在构造时建立（同步等结果，失败就抛），这样 UI 能立刻拿到错误，
    不用在事件流里等一个迟到的异常。
    """

    def __init__(
        self,
        host: str,
        port: int = 22,
        username: str = "",
        password: str | None = None,
        key_path: str | None = None,
        known_hosts: str = "strict",
        known_hosts_file: str | None = None,
        cols: int = 100,
        rows: int = 30,
        connect_timeout: float = 15.0,
        jumps: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(cols, rows)
        if known_hosts not in KNOWN_HOSTS_MODES:
            raise ValueError(f"unknown known_hosts policy: {known_hosts}")
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_path = key_path
        self.known_hosts = known_hosts
        self.known_hosts_file = Path(known_hosts_file) if known_hosts_file else known_hosts_path()
        self.connect_timeout = connect_timeout
        # 跳板链：顺序是「先跳板、后目标」，每一跳用上一跳的 direct-tcpip 通道
        self.jumps = list(jumps or [])

        self._queue: queue.Queue[object] = queue.Queue()
        _warm_executor()
        if sys.platform == "win32":
            # Proactor 的 close() 在非创建线程里会卡死在 _poll（CI 实测 600s）；
            # SSH 只用 socket，不需要 proactor，换 Selector 更稳、也更好关。
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        self._loop = asyncio.new_event_loop()
        self._loop_ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, name="ssh-loop", daemon=True)
        self._thread.start()
        self._loop_ready.wait(10.0)

        self._conn: asyncssh.SSHClientConnection | None = None
        self._jump_conns: list[asyncssh.SSHClientConnection] = []
        self._proc: asyncssh.SSHClientProcess[bytes] | None = None
        self._pump_task: asyncio.Task[None] | None = None
        self._shell_started = False
        future = asyncio.run_coroutine_threadsafe(self._connect(), self._loop)
        future.result(timeout=connect_timeout + 5.0)

    # ---- 事件循环线程 ----
    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop_ready.set()
        self._loop.run_forever()

    async def _connect_one(
        self,
        host: str,
        port: int,
        *,
        username: str,
        password: str | None,
        key_path: str | None,
        tunnel: Any = None,
    ) -> asyncssh.SSHClientConnection:
        """连一跳（或最终目标）。tunnel 给的是上一跳的 create_connection。"""
        kwargs: dict[str, Any] = {
            "username": username,
            "port": port,
            "connect_timeout": self.connect_timeout,
        }
        if password:
            kwargs["password"] = password
        if key_path:
            kwargs["client_keys"] = [key_path]
        if tunnel is not None:
            kwargs["tunnel"] = tunnel
        if self.known_hosts == "off":
            kwargs["known_hosts"] = None
            return await asyncssh.connect(host, **kwargs)
        self.known_hosts_file.parent.mkdir(parents=True, exist_ok=True)
        self.known_hosts_file.touch(exist_ok=True)
        kwargs["known_hosts"] = str(self.known_hosts_file)
        try:
            return await asyncssh.connect(host, **kwargs)
        except asyncssh.HostKeyNotVerifiable:
            if self.known_hosts != "accept-new":
                raise
            pending = await asyncssh.get_server_host_key(host, port, tunnel=tunnel)
            _remember_host(self.known_hosts_file, _host_entry(host, port), pending)
            return await asyncssh.connect(host, **kwargs)

    async def _connect(self) -> None:
        tunnel: Any = None
        for hop in self.jumps:
            hop_conn = await self._connect_one(
                str(hop["host"]),
                int(hop.get("port") or 22),
                username=str(hop.get("username") or ""),
                password=hop.get("password"),
                key_path=hop.get("key_path"),
                tunnel=tunnel,
            )
            self._jump_conns.append(hop_conn)
            tunnel = hop_conn  # asyncssh 的 tunnel 要的是连接对象（它自带 create_connection）
        self._conn = await self._connect_one(
            self.host,
            self.port,
            username=self.username,
            password=self.password,
            key_path=self.key_path,
            tunnel=tunnel,
        )
        self.pid = None

    async def _open_shell(self) -> None:
        """开 shell 通道并起读协程。传输（SFTP）不需要通道，所以按需调用。"""
        if self._shell_started:
            return
        conn = self._conn
        if conn is None:
            raise OSError("SSH 未连接")
        self._proc = await conn.create_process(
            term_type="xterm-256color",
            term_size=(self.cols, self.rows),
            encoding=None,
        )
        self._shell_started = True
        self._pump_task = asyncio.get_running_loop().create_task(self._pump())

    def start_shell(self) -> None:
        asyncio.run_coroutine_threadsafe(self._open_shell(), self._loop).result(timeout=30.0)

    async def _pump(self) -> None:
        proc = self._proc
        if proc is None:
            return
        try:
            while True:
                chunk = await proc.stdout.read(65536)
                if not chunk:
                    self._queue.put(_EOF)
                    return
                self._queue.put(chunk)
        except (asyncio.CancelledError, asyncssh.Error, OSError):
            self._queue.put(_EOF)

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        return self._loop

    @property
    def conn(self) -> asyncssh.SSHClientConnection | None:
        return self._conn

    # ---- Backend 接口 ----
    def read(self, size: int = 65536) -> bytes:
        try:
            item = self._queue.get(timeout=0.25)
        except queue.Empty:
            return b""
        if item is _EOF:
            self._queue.put(_EOF)  # 让后续 read 立刻返回空，而不是每 0.25s 醒一次
            return b""
        data = item if isinstance(item, bytes) else b""
        return data[:size]

    def write(self, data: bytes) -> None:
        proc = self._proc
        if proc is None:
            raise OSError("ssh session is not connected")
        self._loop.call_soon_threadsafe(proc.stdin.write, data)

    def _apply_size(self, cols: int, rows: int) -> None:
        proc = self._proc
        if proc is None:
            return
        self._loop.call_soon_threadsafe(proc.change_terminal_size, cols, rows)

    async def _shutdown(self, conn: asyncssh.SSHClientConnection) -> None:
        """在事件循环里体面收尾：先关连接（读协程会随之结束），再停循环。

        直接 call_soon_threadsafe(loop.stop) 会让还在 pending 的协程被
        「Task was destroyed but it is pending」投诉，所以取消后要等它退出。
        """
        try:
            conn.close()
            task = self._pump_task
            if task is not None and not task.done():
                with contextlib.suppress(asyncio.CancelledError, TimeoutError, Exception):
                    await asyncio.wait_for(asyncio.shield(task), 1.0)
                if not task.done():
                    task.cancel()
            with contextlib.suppress(TimeoutError, Exception):
                await asyncio.wait_for(conn.wait_closed(), 1.0)
        finally:
            self._loop.stop()

    def close(self) -> None:
        conn = self._conn
        if conn is None:
            return
        self._conn = None
        # 不等这个协程的结果：它自己要 loop.stop()，等结果会和停止互相等。
        with contextlib.suppress(RuntimeError):
            self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._shutdown(conn)))
        if self._thread.is_alive():
            self._thread.join(2.0)
        # 必须显式关掉事件循环：留着等 GC 会在别的线程里触发 proactor 的
        # close()，Windows 上会卡死在 _poll（CI 实测：上传挂 600s）
        with contextlib.suppress(RuntimeError, Exception):
            self._loop.close()
