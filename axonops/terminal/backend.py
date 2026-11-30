"""PTY 后端：POSIX 用 pty，Windows 用 ConPTY（pywinpty）。

只要四件事：read / write / resize / close。Ctrl+C 不算 write 的特例——
Windows 上 0x03 未必触发 CTRL_C_EVENT（CI 实测不触发），所以单独给 interrupt()。
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
from typing import Any

IS_WIN = sys.platform == "win32"


class Backend:
    def __init__(self, cols: int = 100, rows: int = 30) -> None:
        self.cols = cols
        self.rows = rows
        self.proc: Any = None
        self.pid: int | None = None

    def read(self, size: int = 65536) -> bytes:
        raise NotImplementedError

    def write(self, data: bytes) -> None:
        raise NotImplementedError

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self._apply_size(cols, rows)

    def _apply_size(self, cols: int, rows: int) -> None:
        raise NotImplementedError

    def interrupt(self) -> None:
        """发 Ctrl+C。缺省就是写 0x03，Unix 下正确。"""
        self.write(b"\x03")

    def close(self) -> None:
        raise NotImplementedError


class PosixPty(Backend):
    def __init__(self, cols: int = 100, rows: int = 30, shell: str | None = None) -> None:
        # 这些模块只在 POSIX 存在；用 importlib 取，mypy 在 Windows 平台上就不会去查它们的属性
        subprocess = importlib.import_module("subprocess")
        pty = importlib.import_module("pty")
        termios = importlib.import_module("termios")
        fcntl = importlib.import_module("fcntl")
        struct = importlib.import_module("struct")

        super().__init__(cols, rows)
        self._fcntl = fcntl
        self._struct = struct
        self._termios = termios
        master, slave = pty.openpty()
        self.master = master
        self._apply_size(cols, rows)
        env = dict(os.environ, TERM="xterm-256color", LANG="C.UTF-8")
        env.setdefault("PS1", "$ ")
        argv = [shell or os.environ.get("SHELL") or "/bin/bash", "--norc", "--noprofile", "-i"]
        self.proc = subprocess.Popen(
            argv,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            close_fds=True,
            env=env,
        )
        self.pid = self.proc.pid
        os.close(slave)

    def _apply_size(self, cols: int, rows: int) -> None:
        self._fcntl.ioctl(
            self.master,
            self._termios.TIOCSWINSZ,
            self._struct.pack("HHHH", rows, cols, 0, 0),
        )

    def read(self, size: int = 65536) -> bytes:
        return os.read(self.master, size)

    def write(self, data: bytes) -> None:
        os.write(self.master, data)

    def close(self) -> None:
        with contextlib.suppress(ProcessLookupError, OSError):
            self.proc.kill()
        with contextlib.suppress(OSError):
            os.close(self.master)


class WinConPty(Backend):
    """pywinpty（ConPTY）。Ctrl+C 走 AttachConsole + GenerateConsoleCtrlEvent。"""

    def __init__(self, cols: int = 100, rows: int = 30) -> None:
        try:
            winpty = importlib.import_module("winpty")
        except ModuleNotFoundError as exc:  # pragma: no cover - 只在 Windows 触发
            raise SystemExit("Windows 需要 pywinpty：uv sync --extra winpty") from exc
        super().__init__(cols, rows)
        self._pty = winpty.PTY(cols, rows)
        self._pty.spawn(os.environ.get("COMSPEC", "cmd.exe")) 
        self.pid = getattr(self._pty, "pid", None)

    def read(self, size: int = 65536) -> bytes:
        try:
            chunk = self._pty.read(blocking=False) 
        except Exception:  # noqa: BLE001 - 进程退出时 pywinpty 抛 EOFError
            return b""
        return chunk.encode("utf-8", "replace") if isinstance(chunk, str) else bytes(chunk)

    def write(self, data: bytes) -> None:
        self._pty.write(data.decode("utf-8", "replace")) 

    def _apply_size(self, cols: int, rows: int) -> None:
        self._pty.set_size(cols, rows) 

    def interrupt(self) -> None:
        """先把 0x03 写进去（多数情况就够），不行再走控制台事件。"""
        self.write(b"\x03")
        if self.pid and sys.platform == "win32":
            self._console_ctrl_event(self.pid)

    @staticmethod
    def _console_ctrl_event(pid: int) -> None:
        """AttachConsole(pid) → GenerateConsoleCtrlEvent(CTRL_C_EVENT, 0) → FreeConsole。

        进程自己已经属于某个控制台时 AttachConsole 会失败，先 FreeConsole。
        全程用 suppress 包住：这只是尽力而为的兜底，失败不该让终端挂掉。
        """
        import ctypes

        windll = getattr(ctypes, "windll", None)
        if windll is None:  # 非 Windows（类型检查时也会走到这里）
            return
        kernel32 = windll.kernel32 
        with contextlib.suppress(Exception):
            kernel32.FreeConsole()
        if not kernel32.AttachConsole(pid):
            return
        try:
            kernel32.GenerateConsoleCtrlEvent(0, 0)  # 0 = CTRL_C_EVENT, 0 = 整组
        finally:
            with contextlib.suppress(Exception):
                kernel32.FreeConsole()

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._pty.close() 


def create_backend(cols: int = 100, rows: int = 30) -> Backend:
    return WinConPty(cols, rows) if IS_WIN else PosixPty(cols, rows)
