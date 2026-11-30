"""SFTP 传输：真 asyncssh 服务端 + 真文件系统（chroot 到临时目录）。"""

from __future__ import annotations

import asyncio
import faulthandler
import os
import threading
import time
import traceback
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import asyncssh
import pytest

from axonops.ssh.session import SshBackend
from axonops.ssh.sftp import SshSftp

PASSWORD = "sftp-pass"

# Windows CI 上出现过单条上传挂死 600s：卡住时把各线程栈打出来，别靠猜
if os.environ.get("AXONOPS_STACK_DUMP"):
    faulthandler.dump_traceback_later(90, repeat=True)


class _Server(asyncssh.SSHServer):
    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return password == PASSWORD


class _ShellSession(asyncssh.SSHServerSession):
    """同时提供 shell（终端测试用）与 sftp 子系统；sftp 由 sftp_factory 接管。"""

    def connection_made(self, chan: asyncssh.SSHServerChannel) -> None:
        chan.write("sftp-device\r\n")

    def shell_requested(self) -> bool:
        return True


class _Device:
    def __init__(self, root: Path) -> None:
        self.root = root
        if os.name == "nt":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        self.loop = asyncio.new_event_loop()
        self.port = 0
        self._server: Any = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(10)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        # Windows runner 上 create_server 偶发失败：把栈打出来并重试，别静默卡 10 秒
        for attempt in range(3):
            try:
                self.loop.run_until_complete(self._start())
                break
            except Exception:
                traceback.print_exc()
                if attempt == 2:
                    raise
                time.sleep(0.5)
        self.loop.run_forever()

    async def _start(self) -> None:
        key = asyncssh.generate_private_key("ssh-ed25519")
        root = str(self.root).encode()
        self._server = await asyncssh.create_server(
            _Server,
            "127.0.0.1",
            0,
            server_host_keys=[key],
            # sftp_factory 只有在有 session/process 工厂时才走 SSHServerStreamSession
            session_factory=_ShellSession,
            sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=root),
        )
        self.port = int(self._server.sockets[0].getsockname()[1])
        self._ready.set()

    def stop(self) -> None:
        async def _close() -> None:
            if self._server is not None:
                self._server.close()
                await self._server.wait_closed()

        asyncio.run_coroutine_threadsafe(_close(), self.loop).result(timeout=5)
        self.loop.call_soon_threadsafe(self.loop.stop)
        if hasattr(self, "_thread"):
            self._thread.join(5)
        # 不显式 close 的话，GC 在别的线程里关 proactor 会卡住（CI 实测 600s 超时）
        import contextlib as _ctx

        with _ctx.suppress(Exception):
            self.loop.close()


@pytest.fixture()
def device(tmp_path: Path) -> Iterator[_Device]:
    root = tmp_path / "remote"
    root.mkdir()
    server = _Device(root)
    try:
        yield server
    finally:
        server.stop()


def _connect(device: _Device) -> SshBackend:
    return SshBackend(
        "127.0.0.1",
        device.port,
        username="ops",
        password=PASSWORD,
        known_hosts="off",
    )


def test_upload_download_roundtrip(device: _Device, tmp_path: Path) -> None:
    payload = bytes(range(256)) * 4096  # 1 MiB，跨多个 256KB 块
    source = tmp_path / "big.bin"
    source.write_bytes(payload)
    backend = _connect(device)
    try:
        sftp = SshSftp(backend)
        result = sftp.upload(source, "big.bin")
        assert result["bytes"] == len(payload)
        assert result["resumed_from"] == 0
        assert (device.root / "big.bin").read_bytes() == payload

        target = tmp_path / "out.bin"
        got = sftp.download("big.bin", target)
        assert got["bytes"] == len(payload)
        assert target.read_bytes() == payload
        sftp.close()
    finally:
        backend.close()


def test_upload_resumes_from_remote_size(device: _Device, tmp_path: Path) -> None:
    payload = b"A" * 1000 + b"B" * 1000
    source = tmp_path / "resume.bin"
    source.write_bytes(payload)
    (device.root / "resume.bin").write_bytes(payload[:1000])  # 远端已有前半截
    backend = _connect(device)
    try:
        sftp = SshSftp(backend)
        result = sftp.upload(source, "resume.bin")
        assert result["resumed_from"] == 1000
        assert (device.root / "resume.bin").read_bytes() == payload
        sftp.close()
    finally:
        backend.close()


def test_progress_is_reported(device: _Device, tmp_path: Path) -> None:
    source = tmp_path / "p.bin"
    source.write_bytes(b"x" * 600_000)
    seen: list[tuple[int, int]] = []
    backend = _connect(device)
    try:
        sftp = SshSftp(backend)
        sftp.upload(source, "p.bin", progress=lambda done, total: seen.append((done, total)))
        assert seen and seen[-1][0] == seen[-1][1] == 600_000
        sftp.close()
    finally:
        backend.close()
