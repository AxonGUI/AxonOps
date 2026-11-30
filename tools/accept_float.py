"""浮窗验收：真顶层窗口 + 真置顶 + 共用对话库。

覆盖：开浮窗后应用里真的多了一个顶层窗口（不是网页里的 div）、它置顶、
加载的是 /float 那一页、关掉只是隐藏（不销毁，避开 QWebEngineView 析构崩）、
主窗口在浮窗开着时通道照常可用。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_float.py`
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, isolated_home
from axon import AxonGUI


def _wait(fn, timeout: float = 20.0):
    """轮询到 fn() 为真；返回最后一次的值。"""
    deadline = time.time() + timeout
    value = None
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()
        time.sleep(0.05)
    return value


def _other_window(main_view):
    """除主窗口之外的第一个窗口（浮窗），没有就 None。

    不用名字判断：`AxonGUI.windows()` 给的是窗口对象列表，名字不是稳定属性；
    「不是主窗口的那个」才是浮窗，判据最稳。
    """
    for name in AxonGUI.windows():
        if name == getattr(main_view, "web_name", "main"):
            continue
        return AxonGUI.instance_dict.get(name)
    return None


def main() -> int:
    isolated_home("float")
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ.setdefault("AXONOPS_TEST_HOOKS", "1")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    view = importlib.import_module("axonops.app").main(block=False)
    deadline = time.time() + 20
    while time.time() < deadline and not _js(app, view, "!!document.querySelector('[data-region]')", 1.0):
        app.processEvents()
        time.sleep(0.05)

    ok = False
    detail = ""
    try:
        toggled = _call(app, view, "float", "toggle", [])
        if not isinstance(toggled, dict) or not toggled.get("open"):
            raise RuntimeError(f"toggle 没报打开：{toggled}")
        window = _wait(lambda: _other_window(view), 20.0)
        if window is None:
            raise RuntimeError("应用里没有出现第二个窗口")
        if not _wait(lambda: window.isVisible(), 15.0):
            raise RuntimeError("浮窗存在但不可见")
        flags = int(window.windowFlags())
        if not flags & int(Qt.WindowType.WindowStaysOnTopHint):
            raise RuntimeError("浮窗没有置顶标志")
        if "对话" not in window.windowTitle():
            raise RuntimeError(f"浮窗标题不对：{window.windowTitle()!r}")
        loaded = _wait(lambda: _js(app, window, "!!document.querySelector('[data-testid=ai]')", 1.0), 20.0)
        if not loaded:
            raise RuntimeError("浮窗里没有 AI 面板（/float 页没起来）")
        # 主窗口在浮窗开着时通道照常可用
        state = _call(app, view, "float", "state", [])
        if not state.get("open"):
            raise RuntimeError(f"state 说没开：{state}")
        conns = _call(app, view, "conn", "list", [])
        if conns is None:
            raise RuntimeError("主窗口通道在浮窗打开后不可用了")
        # 关：只隐藏不销毁
        _call(app, view, "float", "toggle", [])
        if not _wait(lambda: not window.isVisible(), 10.0):
            raise RuntimeError("浮窗没有隐藏")
        if _other_window(view) is None or _other_window(view) is not window:
            raise RuntimeError("浮窗被销毁了（应该只是隐藏）")
        ok = True
        detail = "第二顶层窗口→可见→置顶→/float 已加载 AI 面板→主窗口通道可用→关=隐藏不销毁"
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        window = _other_window(view)
        if window is not None:
            with contextlib.suppress(Exception):
                _call(app, view, "float", "toggle", [])
                window.setParent(None)
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  浮窗（真顶层窗口 + 置顶 + 共用通道）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
