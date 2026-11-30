"""串口后端。

串口没有 shell、没有协商，读到的就是字节流；所以后端只做三件事：
打开、搬运、关闭。`resize()` 记下尺寸（某些设备靠 DTR/RTS 或自定义
协议感知窗口，本项目不猜），`interrupt()` 照常写 0x03——设备是否把它
当 Ctrl+C 由设备自己决定。
"""

from __future__ import annotations

import contextlib
import importlib
import queue
import threading
from typing import Any

from ..terminal.backend import Backend

PARITIES = {"none": "N", "even": "E", "odd": "O", "mark": "M", "space": "S"}


class SerialBackend(Backend):
    """pyserial 的同步读线程 + 有界队列。

    串口设备常常「一次只来几个字节」，所以读线程的 timeout 设小一点，
    攒够就推；队列上限 1 MiB，超了丢最旧的——串口数据可以丢，但不能把
    内存吃光。
    """

    def __init__(
        self,
        device: str,
        baudrate: int = 115200,
        bytesize: int = 8,
        parity: str = "none",
        stopbits: float = 1.0,
        cols: int = 100,
        rows: int = 30,
    ) -> None:
        super().__init__(cols, rows)
        serial_mod = importlib.import_module("serial")
        self.device = device
        self.baudrate = int(baudrate)
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=256)
        self._closed = threading.Event()
        try:
            self._port = serial_mod.Serial(
                device,
                baudrate=self.baudrate,
                bytesize=int(bytesize),
                parity=PARITIES.get(parity, "N"),
                stopbits=float(stopbits),
                timeout=0.05,
                write_timeout=2.0,
            )
        except Exception as exc:  # 打不开要把原因原样给用户
            raise RuntimeError(f"打开串口 {device} 失败：{exc}") from exc
        self._reader = threading.Thread(target=self._pump, name="serial-read", daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        while not self._closed.is_set():
            try:
                data = self._port.read(self._port.in_waiting or 1)
            except Exception:  # noqa: BLE001 - 设备拔出时 read 会抛，按断开处理
                break
            if data:
                try:
                    self._queue.put_nowait(data)
                except queue.Full:
                    with contextlib.suppress(queue.Empty):
                        self._queue.get_nowait()

    def read(self, size: int = 65536) -> bytes:
        try:
            first = self._queue.get(timeout=0.25)
        except queue.Empty:
            return b""
        chunks = [first]
        total = len(first)
        while total < size:
            try:
                chunk = self._queue.get_nowait()
            except queue.Empty:
                break
            chunks.append(chunk)
            total += len(chunk)
        return b"".join(chunks)

    def write(self, data: bytes) -> None:
        if self._closed.is_set():
            return
        self._port.write(data)

    def _apply_size(self, cols: int, rows: int) -> None:
        # 串口没有窗口概念，记下即可（将来设备协议要尺寸时有地方取）。
        self.cols, self.rows = cols, rows

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        with contextlib.suppress(Exception):
            self._port.close()
        self._reader.join(timeout=2.0)

    @property
    def info(self) -> dict[str, Any]:
        return {"device": self.device, "baudrate": self.baudrate, "kind": "serial"}
