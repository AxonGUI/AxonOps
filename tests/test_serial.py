"""串口后端：配置存储 + 真 pty 回环（POSIX 上把 pty 当串口用）。"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from typing import Any

import pytest

from axonops.connections.store import ConnectionStore
from axonops.serial.session import SerialBackend

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="pty 只有 POSIX 有")


def _wait(fn: Callable[[], Any], timeout: float = 3.0) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.02)
    return None


def _read_until(backend: SerialBackend, expected: bytes, timeout: float = 3.0) -> bytes:
    """串口一次可能只来一个字节，攒到 expected 长度为止。"""
    deadline = time.time() + timeout
    buffer = b""
    while time.time() < deadline and len(buffer) < len(expected):
        buffer += backend.read(256)
    return buffer


@posix_only
def test_serial_round_trip_over_pty() -> None:
    import pty

    master, slave = pty.openpty()
    path = os.ttyname(slave)
    backend = SerialBackend(device=path, baudrate=115200)
    try:
        os.write(master, b"DEVICE-HELLO")
        assert _read_until(backend, b"DEVICE-HELLO") == b"DEVICE-HELLO"

        backend.write(b"CLIENT-DATA")
        assert _wait(lambda: os.read(master, 64)) == b"CLIENT-DATA"
    finally:
        backend.close()
        os.close(master)
        os.close(slave)


def test_serial_open_failure_is_readable() -> None:
    with pytest.raises(RuntimeError, match="打开串口"):
        SerialBackend(device="/dev/definitely-not-a-port")


def test_serial_config_round_trips_through_store(tmp_path) -> None:
    store = ConnectionStore(tmp_path / "axonops.db")
    conn_id = store.save(
        {
            "name": "路由器",
            "host": "/dev/ttyUSB0",
            "port": 0,
            "protocol": "serial",
            "serial_config": {"baud": 9600, "parity": "even", "bytesize": 7, "stopbits": 2},
        }
    )
    profile = store.get(conn_id)
    assert profile is not None
    assert profile["protocol"] == "serial"
    assert profile["serial_config"] == {"baud": 9600, "parity": "even", "bytesize": 7, "stopbits": 2}
    # 没给 serial_config 的老档案读出来是空 dict，不是 None
    other = store.save({"name": "ssh", "host": "h"})
    loaded = store.get(other)
    assert loaded is not None and loaded["serial_config"] == {}
