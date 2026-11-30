"""Telnet 后端：IAC 状态机 + 真 socket 往返。

服务端也是 asyncio（同进程另一线程），验的是「协商被正确回」与「0xFF 被转义」，
不依赖任何网络设备。
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time

import pytest

from axonops.telnet.session import DO, IAC, SB, SE, WILL, TelnetBackend, TelnetFilter


def test_filter_accepts_sga_and_data():
    f = TelnetFilter()
    data, reply = f.feed(bytes([IAC, WILL, 3]) + b"hi")
    assert data == b"hi"
    assert reply == bytes([IAC, DO, 3])


def test_filter_refuses_echo_and_unescapes_iac():
    f = TelnetFilter()
    data, reply = f.feed(bytes([IAC, WILL, 1]) + bytes([IAC, IAC]) + b"x")
    assert data == b"\xffx"
    assert reply == bytes([IAC, 254, 1])  # DONT ECHO


def test_filter_swallows_subnegotiation():
    f = TelnetFilter()
    data, reply = f.feed(bytes([IAC, SB, 24, 1, IAC, SE]) + b"ok")
    assert data == b"ok"
    assert reply == b""


def test_filter_naws_on_do():
    f = TelnetFilter(cols=132, rows=43)
    _, reply = f.feed(bytes([IAC, 253, 31]))  # IAC DO NAWS
    assert reply.startswith(bytes([IAC, WILL, 31, IAC, SB, 31]))
    assert reply.endswith(bytes([IAC, SE]))
    assert reply[6:10] == bytes([0, 132, 0, 43])


class FakeTelnet:
    """最小 telnet 服务端：发协商、回显、记录客户端发来的一切。"""

    def __init__(self) -> None:
        self.received = bytearray()
        self.port = 0
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._server: asyncio.AbstractServer | None = None
        self._ready = threading.Event()

    def start(self) -> None:
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._listen(), self._loop).result(timeout=10)
        self._ready.wait(5)

    async def _listen(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        self._ready.set()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(bytes([IAC, WILL, 3]))  # 我会 SGA
        writer.write(bytes([IAC, 253, 31]))  # 请回 NAWS
        writer.write(b"login: ")
        await writer.drain()
        with contextlib.suppress(Exception):
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                self.received.extend(chunk)
                writer.write(chunk)  # 老式 telnet 设备：逐字节回显
                await writer.drain()

    def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread.is_alive():
            self._thread.join(2)
        self._loop.close()


@pytest.fixture()
def server():
    s = FakeTelnet()
    s.start()
    try:
        yield s
    finally:
        s.stop()


def _read_until(backend: TelnetBackend, needle: bytes, timeout: float = 5.0) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        chunk = backend.read()
        if chunk:
            buf.extend(chunk)
            if needle in buf:
                return bytes(buf)
        else:
            time.sleep(0.01)
    raise AssertionError(f"没等到 {needle!r}，收到 {bytes(buf)!r}")


def test_backend_roundtrip_and_negotiation(server: FakeTelnet):
    backend = TelnetBackend("127.0.0.1", server.port)
    try:
        banner = _read_until(backend, b"login: ")
        assert IAC not in banner  # 协商字节不能漏进终端
        backend.write(b"show version\r\n")
        echo = _read_until(backend, b"show version")
        assert b"show version" in echo
    finally:
        backend.close()
    # 客户端必须回过 WILL NAWS（服务端发的是 DO NAWS）
    assert bytes([IAC, WILL, 31]) in bytes(server.received)


def test_backend_escapes_ff(server: FakeTelnet):
    backend = TelnetBackend("127.0.0.1", server.port)
    try:
        _read_until(backend, b"login: ")
        backend.write(b"\xff")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and b"\xff\xff" not in bytes(server.received):
            time.sleep(0.02)
        assert b"\xff\xff" in bytes(server.received)
    finally:
        backend.close()


def test_resize_sends_naws(server: FakeTelnet):
    backend = TelnetBackend("127.0.0.1", server.port, cols=100, rows=30)
    try:
        _read_until(backend, b"login: ")
        backend.resize(140, 50)
        deadline = time.monotonic() + 5
        want = bytes([IAC, SB, 31, 0, 140, 0, 50, IAC, SE])
        while time.monotonic() < deadline and want not in bytes(server.received):
            time.sleep(0.02)
        assert want in bytes(server.received)
    finally:
        backend.close()
