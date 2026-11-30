"""传输列表控制器：界面读这里，而不是自己攒事件。"""

from __future__ import annotations

from typing import Any

from axon import AxonController

from .transfers import transfers


@AxonController(["*"], id="transfer")
class TransferController:
    def list(self) -> list[dict[str, Any]]:
        return transfers().listing()
