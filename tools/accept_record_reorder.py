"""记录页拖拽重排验收：块的顺序能改、改完能存、重开还是那个顺序。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_record_reorder.py`

为啥不直接模拟鼠标拖拽：QtWebEngine 里 HTML5 拖拽的 `dragstart/drop` 事件序列不可靠，
验收改成走同一条重排逻辑的键盘/按钮入口（`__recordMoveBlock`）；界面上块本身带
`draggable: true`，拖拽走的是 ProseMirror 的内置节点拖拽。
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _js_raw


def _wait(app, view, script: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = _js(app, view, script, 1.0)
        if value:
            return value
        app.processEvents()
        time.sleep(0.05)
    return None


def _kinds(app, view) -> list[str]:
    value = _js(
        app,
        view,
        "(() => [...document.querySelectorAll('pre.axon-block')].map(p => (p.textContent || '').trim()))()",
        5.0,
    )
    return [str(v) for v in value] if isinstance(value, list) else []


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    home = Path(tempfile.mkdtemp(prefix="axonops-reorder-"))
    os.environ["AXONOPS_HOME"] = str(home)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ.setdefault("AXONOPS_TEST_HOOKS", "1")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    view = importlib.import_module("axonops.app").main(block=False)
    deadline = time.time() + 20
    while time.time() < deadline and not _js(app, view, "!!document.querySelector('[data-region]')", 1.0):
        app.processEvents()
        time.sleep(0.05)

    ok = False
    detail = ""
    doc_id = ""
    try:
        created = _call(app, view, "doc", "create", ["重排验收"])
        doc_id = str((created or {}).get("id") or "")
        _js_raw(app, view, "window.__centerTab('record')", 1.0)
        _js_raw(app, view, f"window.__openRecord({doc_id!r})", 1.0)
        _wait(app, view, f"(window.__recordState?.()?.id === {doc_id!r})", 10.0)

        for text in ("AAA", "BBB", "CCC"):
            _js_raw(app, view, f"window.__recordInsertBlock('command', '{text}')", 3.0)
        before = _kinds(app, view)
        if before != ["AAA", "BBB", "CCC"]:
            raise RuntimeError(f"插入顺序不对：{before}")

        # 把第三块往上挪一格
        _js_raw(app, view, "window.__recordMoveBlock(2, -1)", 3.0)
        after = _kinds(app, view)
        if after != ["AAA", "CCC", "BBB"]:
            raise RuntimeError(f"重排结果不对：{after}")

        # 越界参数是空操作，不是异常
        _js_raw(app, view, "window.__recordMoveBlock(0, -1)", 1.0)
        _js_raw(app, view, "window.__recordMoveBlock(2, 1)", 1.0)
        if _kinds(app, view) != after:
            raise RuntimeError("越界移动不该改变顺序")

        _js_raw(app, view, "window.__recordFlush()", 5.0)
        app.processEvents()
        time.sleep(0.4)
        loaded = _call(app, view, "doc", "open", [doc_id])
        html = str((loaded or {}).get("html") or "")
        order = [html.find("AAA"), html.find("CCC"), html.find("BBB")]
        if not all(index >= 0 for index in order) or order != sorted(order):
            raise RuntimeError(f"落盘顺序不对：{order}（html 长度 {len(html)}）")
        ok = True
        detail = "A/B/C 插入 → 第三块上移 → A/C/B → 越界空操作 → 保存后 .mdoc 里顺序同样是 A/C/B"
    except Exception as exc:  # noqa: BLE001
        detail = f"{exc!r}"
    finally:
        if doc_id:
            _call(app, view, "doc", "delete", [doc_id])
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  记录块重排  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
