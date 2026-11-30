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
    server.listen(4)
    threading.Thread(target=lambda: [server.accept() for _ in range(4)], daemon=True).start()
    return server, int(server.getsockname()[1])


def test_parse_ports_ranges_and_dedup() -> None:
    assert parse_ports("22,80,8000-8002,80") == [22, 80, 8000, 8001, 8002]


@pytest.mark.parametrize("spec", ["", "abc", "8000-7999", "0", "70000", "1-300"])
def test_parse_ports_rejects_bad_input(spec: str) -> None:
    with pytest.raises(ScanError):
        parse_ports(spec)


def test_scan_finds_listener_and_skips_closed_port() -> None:
    server, port = _listening_socket()
    try:
        closed = port + 1 if port < 65000 else port - 1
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
