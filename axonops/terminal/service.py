"""终端服务：读 PTY → 16ms 合帧 → 一次推给前端。

与探针里的 Pump 同一套参数（32KB/帧，实测最优），但按会话管理，
并且不阻塞 Qt 主线程：读在独立线程，发送在 QTimer 回调（主线程）。
"""

from __future__ import annotations

import base64
import contextlib
import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QObject

from .backend import Backend, create_backend

FRAME_MS = 16
MAX_CHUNK = 32 * 1024


class TerminalSession(QObject):
    def __init__(
        self,
        session_id: str,
        emit: Callable[[str, list[object]], object],
        cols: int = 100,
        rows: int = 30,
        backend: Backend | None = None,
    ) -> None:
        super().__init__()
        self.session_id = session_id
        self._emit = emit
        # 本地终端与 SSH 只差一个 backend；连接在构造前建好，失败直接抛给调用方
        self.backend: Backend = backend if backend is not None else create_backend(cols, rows)
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read_loop, name=f"pty-{session_id}", daemon=True)
        # 不用 QTimer：控制器方法可能在 ThreadPoolExecutor 线程里跑，那里没有事件循环，
        # 计时器永远不会触发（实测 frames 恒为 0）。合帧线程与线程模型无关。
        self._flush_thread = threading.Thread(
            target=self._flush_loop, name=f"flush-{session_id}", daemon=True
        )
        self.bytes_in = 0
        self.bytes_out = 0
        self.frames = 0
        self.started_at = time.monotonic()

    def start(self) -> None:
        self._thread.start()
        self._flush_thread.start()

    def _flush_loop(self) -> None:
        while not self._stop.wait(FRAME_MS / 1000):
            self._flush()

    def _read_loop(self) -> None:
        while not self._stop.is_set():
            try:
                chunk = self.backend.read()
            except OSError:
                break
            if not chunk:
                # 读到空：进程可能已退出，歇一下再看，别把 CPU 打满
                if self._stop.wait(0.02):
                    break
                continue
            with self._lock:
                self._buf.extend(chunk)

    def _flush(self) -> None:
        if self._stop.is_set():
            return
        with self._lock:
            if not self._buf:
                return
            data = bytes(self._buf[:MAX_CHUNK])
            del self._buf[:MAX_CHUNK]
        self.frames += 1
        self.bytes_out += len(data)
        self._emit("term:data", [self.session_id, base64.b64encode(data).decode("ascii")])

    # ---- 前端调用 ----
    def write(self, data: bytes) -> None:
        self.bytes_in += len(data)
        self.backend.write(data)

    def resize(self, cols: int, rows: int) -> None:
        self.backend.resize(cols, rows)

    def inject(self, data: bytes) -> None:
        """把字节塞进输出缓冲，等价于「设备刚刚说了这些」。

        只给验收用（`AXONOPS_TEST_HOOKS=1`）：否则串口/Telnet 的编码切换
        在 CI 上没法造出真实设备字节——Windows 没有假串口，cmd 里也没有
        可靠的方式吐任意字节。走的是和真实读线程同一个 `_buf`/合帧路径。
        """
        if data:
            with self._lock:
                self._buf.extend(data)

    def interrupt(self) -> None:
        self.backend.interrupt()

    def close(self) -> None:
        self._stop.set()
        for thread in (self._thread, self._flush_thread):
            if thread.is_alive():
                thread.join(1.0)
        with contextlib.suppress(OSError):
            self.backend.close()

    def stats(self) -> dict[str, object]:
        return {
            "session": self.session_id,
            "bytes_in": self.bytes_in,
            "bytes_out": self.bytes_out,
            "frames": self.frames,
            "elapsed": round(time.monotonic() - self.started_at, 3),
        }


class TerminalService:
    """按 session_id 管多个终端；发送由调用方给的 emit 决定（应用里是 AxonEvent）。"""

    def __init__(self, emit: Callable[[str, list[object]], object]) -> None:
        self._emit = emit
        self.sessions: dict[str, TerminalSession] = {}

    def open(
        self,
        session_id: str,
        cols: int = 100,
        rows: int = 30,
        backend: Backend | None = None,
    ) -> TerminalSession:
        if session_id in self.sessions:
            return self.sessions[session_id]
        session = TerminalSession(session_id, self._emit, cols, rows, backend)
        session.start()
        self.sessions[session_id] = session
        return session

    def get(self, session_id: str) -> TerminalSession | None:
        return self.sessions.get(session_id)

    def inject(self, session_id: str, data: bytes) -> bool:
        session = self.sessions.get(session_id)
        if session is None:
            return False
        session.inject(data)
        return True

    def close(self, session_id: str) -> None:
        session = self.sessions.pop(session_id, None)
        if session is not None:
            session.close()

    def close_all(self) -> None:
        for session_id in list(self.sessions):
            self.close(session_id)
