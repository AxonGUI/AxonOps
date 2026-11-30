"""记录文档控制器：`.mdoc` 的新建 / 保存 / 读取 / 列表 / 删除。

M2 起富文本整篇以 HTML 存（TipTap），`blocks` 只留给 M0 的纯文本与迁移。
前端只认这里的方法，换存储实现时前端不用动。
"""

from __future__ import annotations

import builtins
import contextlib
from typing import Any

from axon import AxonController, AxonEvent

from . import search as search_mod
from . import store


def _notify(action: str) -> None:
    """记录页的树/正文靠这条事件刷新：面板之间不互相调用。"""
    with contextlib.suppress(Exception):
        from ..terminal.runtime import web_name

        AxonEvent.dispatch_js_event(web_name(), "doc:changed", [action])


@AxonController("*", id="doc")
class DocumentController:
    def list(self) -> builtins.list[dict[str, Any]]:
        search_mod.ensure_index()
        return store.listing()

    def create(self, title: str = "未命名记录") -> dict[str, Any]:
        document = store.new(str(title) or "未命名记录")
        store.save(document, store.path_for(document.id))
        _notify("created")
        return {"ok": True, "id": document.id, "title": document.title, "html": ""}

    def open(self, doc_id: str) -> dict[str, Any]:
        try:
            document = store.load(store.path_for(str(doc_id)))
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": f"读取失败：{exc}"}
        return {
            "ok": True,
            "id": document.id,
            "title": document.title,
            "html": document.html,
            "text": "\n\n".join(block.text for block in document.blocks),
        }

    def save(self, doc_id: str, title: str, html: str) -> dict[str, Any]:
        try:
            path = store.path_for(str(doc_id))
            document = store.load(path)
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": f"保存失败：{exc}"}
        document.title = str(title) or document.title
        document.html = str(html)
        try:
            store.save(document, path)
        except OSError as exc:
            return {"ok": False, "error": f"保存失败：{exc}"}
        _notify("saved")
        return {"ok": True, "id": document.id, "updated": document.updated}

    def search(self, text: str, limit: int = 20) -> builtins.list[dict[str, Any]]:
        """全文检索：标题与正文都算，返回带 `<mark>` 的片段。"""
        return search_mod.search(text, limit)

    def delete(self, doc_id: str) -> dict[str, Any]:
        try:
            path = store.path_for(str(doc_id))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        try:
            path.unlink()
        except FileNotFoundError:
            return {"ok": True, "removed": False}
        except OSError as exc:
            return {"ok": False, "error": f"删除失败：{exc}"}
        _notify("deleted")
        return {"ok": True, "removed": True}
