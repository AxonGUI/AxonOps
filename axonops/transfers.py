"""传输记录：上传/下载的进度与结果，给界面上的传输列表用。

为什么要有这一层：`transfer:progress` 事件是"瞬时"的，页面切走、窗口重开就丢了。
用户想知道"刚才那个 500MB 传到哪了"，得有一个能重新读回来的地方。
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Any

_ids = itertools.count(1)


@dataclass
class Transfer:
    id: str
    name: str
    direction: str
    total: int
    done: int = 0
    state: str = "running"  # running | done | failed
    error: str = ""
    started: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "direction": self.direction,
            "total": self.total,
            "done": self.done,
            "state": self.state,
            "error": self.error,
            "started": self.started,
        }


class Transfers:
    """进程内环形记录（最近 50 条）。"""

    def __init__(self, keep: int = 50) -> None:
        self._items: list[Transfer] = []
        self._keep = keep

    def start(self, name: str, direction: str, total: int) -> Transfer:
        item = Transfer(id=f"t{next(_ids)}", name=name, direction=direction, total=total)
        self._items.insert(0, item)
        del self._items[self._keep :]
        return item

    def progress(self, item: Transfer, done: int) -> None:
        item.done = max(0, min(done, item.total or done))

    def finish(self, item: Transfer, *, error: str = "") -> None:
        item.state = "failed" if error else "done"
        item.error = error
        if not error:
            item.done = item.total

    def listing(self) -> list[dict[str, Any]]:
        return [item.as_dict() for item in self._items]


_transfers = Transfers()


def transfers() -> Transfers:
    return _transfers
