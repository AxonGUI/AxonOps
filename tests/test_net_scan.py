"""端口扫描：端口解析、边界、真连一个本地监听端口。"""

from __future__ import annotations

import socket
import threading

import pytest

from axonops.net.scan import ScanError, parse_ports, scan


def _listening_socket() -> tuple[socket.socket, int]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(8)

    def accept_forever() -> None:
        # 连上就关：测试只关心「这个端口是开的」，不关心握手内容；
        # 服务器关闭后 accept 会抛 OSError，直接退出线程而不是把异常打进 pytest
        while True:
            try:
                conn, _addr = server.accept()
            except OSError:
                return
            conn.close()

    threading.Thread(target=accept_forever, daemon=True).start()
    return server, int(server.getsockname()[1])


def _closed_port() -> int:
    """找一个确定没人听的端口：先 bind 一次拿号，再确认 connect 连不上。

    不能简单用 `listener_port + 1`：Windows 的临时端口段里随手一个 +1
    都可能正被别的服务占着（CI 上真踩到，断言「应该是关闭」反而失败）。
    """
    for _ in range(32):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
        probe.close()
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
        except OSError:
            return port
    raise RuntimeError("找不到可用的空闲端口")


def test_parse_ports_ranges_and_dedup() -> None:
    assert parse_ports("22,80,8000-8002,80") == [22, 80, 8000, 8001, 8002]


@pytest.mark.parametrize("spec", ["", "abc", "8000-7999", "0", "70000", "1-300"])
def test_parse_ports_rejects_bad_input(spec: str) -> None:
    with pytest.raises(ScanError):
        parse_ports(spec)


def test_scan_finds_listener_and_skips_closed_port() -> None:
    server, port = _listening_socket()
    try:
        closed = _closed_port()
        result = scan("127.0.0.1", f"{port},{closed}", timeout=0.8)
        by_port = {item["port"]: item["open"] for item in result["results"]}  # type: ignore[union-attr]
        assert by_port[port] is True
        assert by_port[closed] is False
        assert result["open"] == 1
    finally:
        server.close()


def test_scan_rejects_whitespace_host() -> None:
    with pytest.raises(ScanError):
        scan("127.0.0.1; rm -rf /", "22")
