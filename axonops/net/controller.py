"""网络工具箱的后端入口：端口扫描 + 每会话流量。"""

from __future__ import annotations

import builtins
import time
from typing import Any

from axon import AxonController

from .scan import ScanError, scan

_SAMPLES: dict[str, tuple[float, int, int]] = {}


def _rate(session: str, bytes_in: int, bytes_out: int) -> dict[str, float]:
    """按相邻两次采样算速率；第一次没有基线就给 0（不编造数字）。"""
    now = time.monotonic()
    previous = _SAMPLES.get(session)
    _SAMPLES[session] = (now, bytes_in, bytes_out)
    if previous is None:
        return {"in_per_sec": 0.0, "out_per_sec": 0.0}
    elapsed = max(now - previous[0], 1e-6)
    return {
        "in_per_sec": round((bytes_in - previous[1]) / elapsed, 1),
        "out_per_sec": round((bytes_out - previous[2]) / elapsed, 1),
    }


@AxonController("*", id="net")
class NetController:
    def scan(self, host: str, ports: str, timeout: float = 0.6) -> dict[str, Any]:
        try:
            return scan(host, ports, timeout)
        except ScanError as exc:
            return {"error": str(exc)}

    def traffic(self) -> builtins.list[dict[str, Any]]:
        from axonops.terminal.runtime import service

        active = service()
        if active is None:
            return []
        rows: builtins.list[dict[str, Any]] = []
        for session_id, session in active.sessions.items():
            stats = session.stats()
            bytes_in = stats.get("bytes_in")
            bytes_out = stats.get("bytes_out")
            if not isinstance(bytes_in, int) or not isinstance(bytes_out, int):
                continue
            rows.append(
                {
                    "session": session_id,
                    **stats,
                    **_rate(session_id, bytes_in, bytes_out),
                }
            )
        return rows
