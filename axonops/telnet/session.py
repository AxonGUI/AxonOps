"""Telnet 后端：IAC 协商 + 最小响应，对外仍是同步 Backend。

与 SSH 同样在专用事件循环线程里跑（终端读线程是同步阻塞的）。
不同点：Telnet 的 0xFF 既是数据也是命令前缀，所以收发都要过一遍转义；
协商只做「必答」的那几种（SGA 接受、NAWS 回窗口大小、其余拒绝），
其余选项一律 WONT/DONT——网络设备上乱答应选项比不答应更容易被晾着。
"""

from __future__ import annotations

import asyncio
import contextlib
import queue
import sys
import threading

from ..terminal.backend import Backend

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
OPT_ECHO, OPT_SGA, OPT_TTYPE, OPT_NAWS = 1, 3, 24, 31
_EOF = object()

# 与 SSH 一样：Windows 上只用 socket，不需要 proactor；proactor 的循环被 GC 时容易卡在 _poll
if sys.platform == "win32":  # pragma: no cover - 只在 Windows 走
    with contextlib.suppress(Exception):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class TelnetFilter:
    """IAC 状态机：吃字节流，吐（应用数据, 要回给对端的协商字节）。"""

    def __init__(self, cols: int = 100, rows: int = 30) -> None:
        self.cols, self.rows = cols, rows
        self._state = "data"
        self._verb = 0

    def feed(self, data: bytes) -> tuple[bytes, bytes]:
        out = bytearray()
        reply = bytearray()
        for byte in data:
            state = self._state
            if state == "data":
                if byte == IAC:
                    self._state = "iac"
                else:
                    out.append(byte)
            elif state == "iac":
                if byte == IAC:
                    out.append(IAC)  # 转义出来的真 0xFF
                    self._state = "data"
                elif byte in (WILL, WONT, DO, DONT):
                    self._verb = byte
                    self._state = "opt"
                elif byte == SB:
                    self._state = "sb"
                else:
                    self._state = "data"  # NOP/GA 等单字节命令，忽略
            elif state == "opt":
                reply.extend(self._answer(self._verb, byte))
                self._state = "data"
            elif state == "sb":
                self._state = "sb_iac" if byte == IAC else "sb"
            else:  # sb_iac：子协商结束（IAC SE），或子协商里转义的 IAC
                self._state = "sb" if byte != SE else "data"
        return bytes(out), bytes(reply)

    def _answer(self, verb: int, opt: int) -> bytes:
        if verb == WILL:
            # 对端要开：SGA 接受，其余拒绝（包括 ECHO——回显由对端负责）
            return bytes([IAC, DO if opt == OPT_SGA else DONT, opt])
        if verb == DO:
            if opt == OPT_SGA:
                return bytes([IAC, WILL, opt])
            if opt == OPT_NAWS:
                return bytes([IAC, WILL, opt]) + self.naws()
            return bytes([IAC, WONT, opt])
        return b""  # DONT / WONT 只是通知，不回

    def naws(self) -> bytes:
        cols = max(0, min(0xFFFF, self.cols)).to_bytes(2, "big")
        rows = max(0, min(0xFFFF, self.rows)).to_bytes(2, "big")
        return bytes([IAC, SB, OPT_NAWS]) + cols + rows + bytes([IAC, SE])


class TelnetBackend(Backend):
    def __init__(
        self,
        host: str,
        port: int = 23,
        cols: int = 100,
        rows: int = 30,
        timeout: float = 10.0,
    ) -> None:
        super().__init__(cols, rows)
        self.host, self.port = host, port
        self._queue: queue.Queue[object] = queue.Queue()
        self._filter = TelnetFilter(cols, rows)
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="telnet-loop", daemon=True
        )
        self._thread.start()
        future = asyncio.run_coroutine_threadsafe(self._connect(), self._loop)
        try:
            self._reader, self._writer = future.result(timeout=timeout)
        except Exception:
            self.close()
            raise
        self._pump_task = asyncio.run_coroutine_threadsafe(self._pump(), self._loop)

    async def _connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout=10.0)

    async def _pump(self) -> None:
        try:
            while True:
                chunk = await self._reader.read(4096)
                if not chunk:
                    break
                data, reply = self._filter.feed(chunk)
                if reply:
                    self._writer.write(reply)
                    with contextlib.suppress(Exception):
                        await self._writer.drain()
                if data:
                    self._queue.put(data)
        except (asyncio.CancelledError, AttributeError):
            pass
        except ConnectionError:
            pass
        finally:
            self._queue.put(_EOF)

    def _drain_queue(self, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is _EOF:
                self._queue.put(_EOF)
                break
            data.extend(item)  # type: ignore[arg-type]
        return bytes(data)

    def read(self, size: int = 65536) -> bytes:
        try:
            first = self._queue.get(timeout=0.05)
        except queue.Empty:
            return b""
        if first is _EOF:
            self._queue.put(_EOF)
            return b""
        if not isinstance(first, (bytes, bytearray)):
            return b""
        data = bytearray(first)
        data.extend(self._drain_queue(size - len(data)))
        return bytes(data)

    def write(self, data: bytes) -> None:
        future = asyncio.run_coroutine_threadsafe(
            self._send(data.replace(b"\xff", b"\xff\xff")), self._loop
        )
        future.result(timeout=10.0)

    async def _send(self, data: bytes) -> None:
        self._writer.write(data)
        await self._writer.drain()

    def _apply_size(self, cols: int, rows: int) -> None:
        self._filter.cols, self._filter.rows = cols, rows
        with contextlib.suppress(Exception):
            future = asyncio.run_coroutine_threadsafe(self._send(self._filter.naws()), self._loop)
            future.result(timeout=5.0)

    def close(self) -> None:
        def _shutdown() -> None:
            self._pump_task.cancel()
            self._writer.close()
            self._loop.stop()

        if self._loop.is_running():
            self._loop.call_soon_threadsafe(_shutdown)
        if self._thread.is_alive():
            self._thread.join(2.0)
        with contextlib.suppress(Exception):
            self._loop.close()
