"""浮窗控制器：前端按钮与快捷键都走这里。"""

from __future__ import annotations

from typing import Any

from axon import AxonController

from . import floatwin


@AxonController(["*"], id="float")
class FloatController:
    def toggle(self) -> dict[str, Any]:
        return floatwin.toggle()

    def state(self) -> dict[str, Any]:
        return floatwin.state()
