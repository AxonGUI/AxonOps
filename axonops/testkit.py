"""给脚本作者用的测试工具箱。

    from axonops.testkit import params, device

    def test_ping(devices):
        p = params()
        with device(p["conn"]) as dev:
            out = dev.run("ping -c 1 127.0.0.1")

脚本由工作台用子进程拉起，参数从环境变量 `AXONOPS_PARAMS`（JSON）传进来。
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .connections.controller import store as conn_store
from .ssh.session import SshBackend


def params() -> dict[str, Any]:
    raw = os.environ.get("AXONOPS_PARAMS") or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


@contextmanager
def device(conn_id: str) -> Iterator[SshBackend]:
    profile = conn_store().get(int(conn_id))
    if profile is None:
        raise KeyError(f"没有这个连接：{conn_id}")
    backend = SshBackend(
        host=str(profile["host"]),
        port=int(profile["port"]),
        username=str(profile["username"]),
        password=None,
        key_path=str(profile["key_path"]) if profile.get("key_path") else None,
        known_hosts=str(profile["known_hosts"]),
    )
    try:
        yield backend
    finally:
        backend.close()
