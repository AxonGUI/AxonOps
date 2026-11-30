"""Spike：asyncssh 在同一进程里同时当「设备服务端」和「客户端」。

要回答三个问题（答案决定 M0/M1 是否这样做）：
1. 能不能在一个 Python 进程里起一个真 SSH 服务端，当集成测试的「设备」？
2. 客户端的 shell 会话能不能像真设备那样一问一答（含中文与分页提示）？
3. 端口转发（direct-tcpip）能不能在同一进程里打通，用来做跳板？
"""

from __future__ import annotations

import asyncio
import os
import socket
import sys
from pathlib import Path

import asyncssh

PASSWORD = "spike-pass"


class FakeDeviceSession(asyncssh.SSHServerSession):
    """最小的「网络设备 shell」：读到一行就按命令回输出。"""

    def __init__(self) -> None:
        self._chan: asyncssh.SSHServerChannel | None = None
        self._buf = b""

    def connection_made(self, chan: asyncssh.SSHServerChannel) -> None:
        self._chan = chan
        chan.write("Warning: Authorized users only.\r\n<S5735>")

    def shell_requested(self) -> bool:
        return True

    def exec_requested(self, command: str) -> bool:
        # 设备上 `ssh host "display clock"` 这类一次性命令：回完就关。
        # 必须在请求回包之后再写输出/退出，所以丢到事件循环下一轮。
        asyncio.get_running_loop().call_soon(self._finish_exec, command.strip())
        return True

    def _finish_exec(self, command: str) -> None:
        self._answer(command)
        assert self._chan is not None
        self._chan.exit(0)
        self._chan.close()

    def data_received(self, data: str, datatype: asyncssh.DataType) -> None:
        self._buf += data.encode()
        while b"\n" in self._buf:
            line, _, self._buf = self._buf.partition(b"\n")
            self._answer(line.decode(errors="replace").strip())

    def _answer(self, cmd: str) -> None:
        assert self._chan is not None
        if cmd.startswith("display version"):
            self._chan.write(
                "\r\nHuawei Versatile Routing Platform Software\r\n"
                "VRP (R) software, Version 5.170 (S5735 V200R019C10SPC500)\r\n"
                "设备型号：S5735-L24T4S-A1\r\n<S5735>"
            )
        elif cmd.startswith("display clock"):
            self._chan.write("\r\n2026-11-30 10:00:00+08:00\r\n<S5735>")
        elif cmd in {"quit", "exit"}:
            self._chan.write("\r\n")
            self._chan.close()
        else:
            self._chan.write(f"\r\nError: Unrecognized command found at '^' position.\r\n<S5735>")


class FakeDeviceServer(asyncssh.SSHServer):
    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return password == PASSWORD

    def session_requested(self) -> asyncssh.SSHServerSession:
        return FakeDeviceSession()

    def connection_requested(
        self, dest_host: str, dest_port: int, orig_host: str, orig_port: int
    ) -> bool:
        # 允许 direct-tcpip：返回 True 表示由 asyncssh 打开到目标的连接
        return dest_host in {"127.0.0.1", "localhost"}


async def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


async def run() -> dict[str, object]:
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    port = await _free_port()
    server = await asyncssh.create_server(
        FakeDeviceServer,
        "127.0.0.1",
        port,
        server_host_keys=[host_key],
        process_factory=None,
    )

    # 一个本地 HTTP 服务，用来验证 direct-tcpip 转发
    web = await asyncio.start_server(lambda r, w: (w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"), w.close()), "127.0.0.1", 0)
    web_port = web.sockets[0].getsockname()[1]

    result: dict[str, object] = {}
    async with asyncssh.connect(
        "127.0.0.1",
        port,
        username="ops",
        password=PASSWORD,
        known_hosts=None,
        client_keys=None,
    ) as conn:
        # 1) shell 一问一答
        proc = await conn.create_process(term_type="xterm-256color", term_size=(40, 120))
        await asyncio.sleep(0.2)
        proc.stdin.write("display version\n")
        await asyncio.sleep(0.3)
        proc.stdin.write("display clock\n")
        await asyncio.sleep(0.3)
        out = proc.stdout.read(4096)
        text = await asyncio.wait_for(out, timeout=3)
        result["shell_contains_version"] = "VRP (R) software" in text
        result["shell_contains_chinese"] = "设备型号" in text
        result["shell_contains_prompt"] = "<S5735>" in text
        proc.stdin.write("exit\n")
        with_close = await asyncio.wait_for(proc.wait_closed(), timeout=3)
        result["shell_closed_cleanly"] = with_close in (0, None, -1)

        # 2) exec 通道
        exec_result = await asyncio.wait_for(conn.run("display clock", check=False), timeout=5)
        result["exec_has_time"] = "2026-11-30" in exec_result.stdout

        # 3) direct-tcpip 端口转发
        reader, writer = await conn.open_connection("127.0.0.1", web_port)
        writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        await writer.drain()
        payload = await asyncio.wait_for(reader.read(200), timeout=5)
        result["forwarded_http"] = b"200 OK" in payload
        writer.close()

    server.close()
    await server.wait_closed()
    web.close()
    await web.wait_closed()
    return result


def main() -> int:
    if sys.platform == "win32":
        policy = asyncio.WindowsSelectorEventLoopPolicy()  # type: ignore[attr-defined]
        asyncio.set_event_loop_policy(policy)
    result = asyncio.run(run())
    print("SPIKE-RESULT", result)
    return 0 if all(v for v in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
