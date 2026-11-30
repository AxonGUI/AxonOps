"""进程内唯一的终端服务：终端控制器与连接控制器共用同一批会话。"""

from __future__ import annotations

import os

from .service import TerminalService

_service: TerminalService | None = None


def web_name() -> str:
    return os.environ.get("AXONOPS_WEB", "main")


def service() -> TerminalService:
    global _service
    if _service is None:
        from axon import AxonEvent

        _service = TerminalService(
            lambda name, args: AxonEvent.dispatch_js_event(web_name(), name, list(args))
        )
    return _service
