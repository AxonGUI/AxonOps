"""记录文档控制器：`.mdoc` 的新建 / 保存 / 读取。

M0 用一个纯文本 body 承载（M2 换成块模型 + TipTap）。前端只和这三个方法打交道，
所以 M2 换实现时前端不用动。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from axon import AxonController

from . import store


@AxonController("*", id="doc")
class DocumentController:
    def __init__(self) -> None:
        self.document = store.new()

    def new(self, title: str = "未命名记录") -> dict[str, Any]:
        self.document = store.new(title)
        return {"id": self.document.id, "title": self.document.title, "text": ""}

    def save(self, path: str, text: str) -> dict[str, Any]:
        self.document.blocks = [store.Block(kind="paragraph", text=str(text))]
        try:
            store.save(self.document, Path(path))
        except OSError as exc:
            return {"ok": False, "error": f"保存失败：{exc}"}
        return {"ok": True, "path": str(path), "title": self.document.title}

    def load(self, path: str) -> dict[str, Any]:
        try:
            document = store.load(Path(path))
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": f"读取失败：{exc}"}
        self.document = document
        text = "\n\n".join(block.text for block in document.blocks)
        return {"ok": True, "id": document.id, "title": document.title, "text": text}
