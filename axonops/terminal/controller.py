"""终端控制器：前端按键/尺寸走这里，输出走 term:data 事件。"""

from __future__ import annotations

import os
from typing import Any

from axon import AxonController

from .service import TerminalService

WEB = os.environ.get("AXONOPS_WEB", "main")


@AxonController("*", id="terminal")
class TerminalController:
    service: TerminalService | None = None

    def _get_service(self) -> TerminalService | None:
        if self.service is None:
            from axon import AxonEvent

            self.service = TerminalService(
                lambda name, args: AxonEvent.dispatch_js_event(WEB, name, list(args))
            )
        return self.service

    def open(self, session: str, cols: int = 100, rows: int = 30) -> dict[str, Any]:
        service = self._get_service()
        if service is None:
            return {"ok": False}
        service.open(session, int(cols), int(rows))
        return {"ok": True, "session": session}

    def write(self, session: str, text: str) -> dict[str, Any]:
        service = self._get_service()
        target = service.get(session) if service else None
        if target is None:
            return {"ok": False, "error": f"会话 {session} 不存在"}
        target.write(text.encode("utf-8"))
        return {"ok": True}

    def key(self, session: str, key: str) -> dict[str, Any]:
        """单个按键（特殊键映射成字节序列）。"""
        mapping = {
            "Enter": b"\r",
            "Backspace": b"\x7f",
            "Tab": b"\t",
            "Escape": b"\x1b",
            "ArrowUp": b"\x1b[A",
            "ArrowDown": b"\x1b[B",
            "ArrowRight": b"\x1b[C",
            "ArrowLeft": b"\x1b[D",
            "Home": b"\x1b[H",
            "End": b"\x1b[F",
            "Delete": b"\x1b[3~",
            "PageUp": b"\x1b[5~",
            "PageDown": b"\x1b[6~",
        }
        service = self._get_service()
        target = service.get(session) if service else None
        if target is None:
            return {"ok": False, "error": f"会话 {session} 不存在"}
        if key == "Interrupt":
            target.interrupt()
            return {"ok": True}
        target.write(mapping.get(key, key.encode("utf-8")))
        return {"ok": True}

    def resize(self, session: str, cols: int, rows: int) -> dict[str, Any]:
        service = self._get_service()
        target = service.get(session) if service else None
        if target is None:
            return {"ok": False}
        target.resize(int(cols), int(rows))
        return {"ok": True}

    def close(self, session: str) -> dict[str, Any]:
        service = self._get_service()
        if service is None:
            return {"ok": False}
        service.close(session)
        return {"ok": True}

    def stats(self, session: str) -> dict[str, Any]:
        service = self._get_service()
        target = service.get(session) if service else None
        return target.stats() if target else {}
