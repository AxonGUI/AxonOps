"""SSH 后端的真连接测试：同进程起 asyncssh 服务端当「设备」。"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import asyncssh
import pytest

from axonops.ssh.session import SshBackend

PASSWORD = "test-pass"


class _EchoSession(asyncssh.SSHServerSession):
    def __init__(self) -> None:
        self._chan: asyncssh.SSHServerChannel | None = None

    def connection_made(self, chan: asyncssh.SSHServerChannel) -> None:
        self._chan = chan
        chan.write("ready\r\n")

    def shell_requested(self) -> bool:
        return True

    def data_received(self, data: str, datatype: asyncssh.DataType) -> None:
        assert self._chan is not None
        self._chan.write(data)


class _EchoServer(asyncssh.SSHServer):
    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return password == PASSWORD

    def session_requested(self) -> asyncssh.SSHServerSession:
        return _EchoSession()


class _DeviceServer:
    """在后台线程的事件循环里跑一个 SSH 服务端。"""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.port = 0
        self._server: Any = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._ready = threading.Event()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._start())
        self._ready.set()
        self.loop.run_forever()

    async def _start(self) -> None:
        host_key = asyncssh.generate_private_key("ssh-ed25519")
        self._server = await asyncssh.create_server(
            _EchoServer, "127.0.0.1", 0, server_host_keys=[host_key]
        )
        self.port = int(self._server.sockets[0].getsockname()[1])

    def start(self) -> _DeviceServer:
        self._thread.start()
        assert self._ready.wait(10.0)
        return self

    def stop(self) -> None:
        async def _close() -> None:
            if self._server is not None:
                self._server.close()
                await self._server.wait_closed()

        try:
            asyncio.run_coroutine_threadsafe(_close(), self.loop).result(timeout=5)
        except TimeoutError:
            # 还有活着的客户端连接时 wait_closed 会一直等；服务端已经不再接新连接即可
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(5.0)


@pytest.fixture()
def device() -> Iterator[_DeviceServer]:
    server = _DeviceServer().start()
    try:
        yield server
    finally:
        server.stop()


def _read_until(backend: SshBackend, marker: bytes, timeout: float = 10.0) -> bytes:
    out = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        chunk = backend.read()
        if chunk:
            out.extend(chunk)
            if marker in out:
                return bytes(out)
        else:
            time.sleep(0.02)
    raise AssertionError(f"没等到 {marker!r}，收到 {bytes(out)!r}")


def test_echo_roundtrip(device: _DeviceServer, tmp_path: Path) -> None:
    backend = SshBackend(
        "127.0.0.1",
        device.port,
        username="ops",
        password=PASSWORD,
        known_hosts="off",
    )
    backend.start_shell()
    try:
        _read_until(backend, b"ready")
        backend.write(b"display version\n")
        assert b"display version" in _read_until(backend, b"display version")
    finally:
        backend.close()


def test_resize_does_not_raise(device: _DeviceServer) -> None:
    backend = SshBackend(
        "127.0.0.1", device.port, username="ops", password=PASSWORD, known_hosts="off"
    )
    backend.start_shell()
    try:
        backend.write(b"x\n")
        _read_until(backend, b"x")
        backend.resize(120, 40)
        backend.write(b"y\n")
        assert b"y" in _read_until(backend, b"y")
    finally:
        backend.close()


def test_wrong_password_fails(device: _DeviceServer) -> None:
    with pytest.raises(asyncssh.PermissionDenied):
        SshBackend(
            "127.0.0.1", device.port, username="ops", password="wrong", known_hosts="off"
        )


def test_strict_rejects_unknown_host(device: _DeviceServer, tmp_path: Path) -> None:
    known = tmp_path / "known_hosts"
    known.touch()
    with pytest.raises(asyncssh.HostKeyNotVerifiable):
        SshBackend(
            "127.0.0.1",
            device.port,
            username="ops",
            password=PASSWORD,
            known_hosts="strict",
            known_hosts_file=str(known),
        )


def test_accept_new_records_and_then_strict_works(device: _DeviceServer, tmp_path: Path) -> None:
    known = tmp_path / "known_hosts"
    first = SshBackend(
        "127.0.0.1",
        device.port,
        username="ops",
        password=PASSWORD,
        known_hosts="accept-new",
        known_hosts_file=str(known),
    )
    first.close()
    text = known.read_text(encoding="utf-8")
    assert f"[127.0.0.1]:{device.port} ssh-ed25519" in text
    second = SshBackend(
        "127.0.0.1",
        device.port,
        username="ops",
        password=PASSWORD,
        known_hosts="strict",
        known_hosts_file=str(known),
    )
    second.close()


class _JumpServer(_EchoServer):
    """跳板：记录它收到的 direct-tcpip 请求（证明目标确实是从它这里穿过去的）。"""

    def __init__(self) -> None:
        self.tunnels: list[tuple[str, int]] = []

    def connection_requested(
        self, dest_host: str, dest_port: int, orig_host: str, orig_port: int
    ) -> bool:
        self.tunnels.append((dest_host, dest_port))
        return True


class _JumpDevice(_DeviceServer):
    def __init__(self) -> None:
        super().__init__()
        self.jump = _JumpServer()

    async def _start(self) -> None:
        host_key = asyncssh.generate_private_key("ssh-ed25519")
        self._server = await asyncssh.create_server(
            lambda: self.jump, "127.0.0.1", 0, server_host_keys=[host_key]
        )
        self.port = int(self._server.sockets[0].getsockname()[1])


def test_jump_chain_tunnels_through_hop(device: _DeviceServer) -> None:
    """经一跳连目标：目标能拿到回显，且跳板上确实出现了 direct-tcpip 请求。"""
    jump = _JumpDevice().start()
    try:
        backend = SshBackend(
            host="127.0.0.1",
            port=device.port,
            username="ops",
            password=PASSWORD,
            known_hosts="off",
            jumps=[
                {
                    "host": "127.0.0.1",
                    "port": jump.port,
                    "username": "ops",
                    "password": PASSWORD,
                }
            ],
        )
        try:
            backend.start_shell()
            backend.write(b"hello-jump\n")
            chunk = b""
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and b"hello-jump" not in chunk:
                chunk += backend.read()
            assert b"hello-jump" in chunk
        finally:
            backend.close()
        # 跳板收到过「连 127.0.0.1:<device.port>」的请求——没有跳板时这条请求不会存在
        assert ("127.0.0.1", device.port) in jump.jump.tunnels
    finally:
        jump.stop()
