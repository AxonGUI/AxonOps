"""端口扫描：只做「本机连出去探一下」，不做 SYN 扫描、不发畸形包。

几个刻意的限制：
- 端口数上限 256：这是给人用的排查工具，不是扫描器；超了直接拒绝而不是慢慢跑。
- 单端口超时 0.1–5 秒、并发 32：既不会把结果拖到不可用，也不会一瞬间向目标打几百个连接。
- 只认 `host:port` 二元组，绝不拼 shell——这里没有 `subprocess`。
"""

from __future__ import annotations

import socket
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

MAX_PORTS = 256
MAX_WORKERS = 32
MIN_TIMEOUT = 0.1
MAX_TIMEOUT = 5.0
COMMON_PORTS = (
    22, 80, 443, 3000, 3306, 3389, 5432, 5672, 6379, 8000, 8080, 8443, 9000, 9090, 27017,
)


class ScanError(ValueError):
    """端口规格不合法。"""


def parse_ports(spec: str | Iterable[int]) -> list[int]:
    """`"22,80,8000-8010"` → `[22, 80, 8000, …, 8010]`；去重、升序。"""
    if not isinstance(spec, str):
        ports = [int(item) for item in spec]
    else:
        ports = []
        for chunk in spec.replace(" ", "").split(","):
            if not chunk:
                continue
            if "-" in chunk:
                left, _, right = chunk.partition("-")
                if not left.isdigit() or not right.isdigit():
                    raise ScanError(f"端口区间不合法：{chunk}")
                start, end = int(left), int(right)
                if start > end:
                    raise ScanError(f"端口区间反了：{chunk}")
                ports.extend(range(start, end + 1))
            else:
                if not chunk.isdigit():
                    raise ScanError(f"端口不是数字：{chunk}")
                ports.append(int(chunk))
    if not ports:
        raise ScanError("没有给出端口")
    bad = [port for port in ports if not 0 < port < 65536]
    if bad:
        raise ScanError(f"端口超出 1–65535：{bad[:3]}")
    unique = sorted(set(ports))
    if len(unique) > MAX_PORTS:
        raise ScanError(f"一次最多扫 {MAX_PORTS} 个端口（给了 {len(unique)} 个）")
    return unique


def _probe(host: str, port: int, timeout: float) -> dict[str, object]:
    started = time.perf_counter()
    sock = None
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        return {"port": port, "open": True, "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    except OSError:
        return {"port": port, "open": False, "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    finally:
        if sock is not None:
            sock.close()


def scan(host: str, ports: str | Iterable[int], timeout: float = 0.6, workers: int = MAX_WORKERS) -> dict[str, object]:
    """扫一批端口；返回 `{host, timeout, results: [{port, open, elapsed_ms}]}`。"""
    host = host.strip()
    if not host or len(host) > 255 or any(ch.isspace() for ch in host):
        raise ScanError(f"主机名不合法：{host!r}")
    timeout = min(MAX_TIMEOUT, max(MIN_TIMEOUT, float(timeout)))
    parsed = parse_ports(ports)
    with ThreadPoolExecutor(max_workers=max(1, min(workers, MAX_WORKERS))) as pool:
        results = list(pool.map(lambda port: _probe(host, port, timeout), parsed))
    return {
        "host": host,
        "timeout": timeout,
        "open": sum(1 for item in results if item["open"]),
        "results": results,
    }
