"""浮动对话窗口：第二个顶层窗口，置顶，和主窗口共用同一个对话库。

为什么不把 AI 面板做成「悬浮 div」：网页里的 div 出不了应用窗口，切到别的程序就看不见。
这里是一个真的顶层窗口（`Qt.WindowStaysOnTopHint`），可以压在任何程序上面。
"""

from __future__ import annotations

from typing import Any

from axon import AxonGUI
from PySide6.QtCore import QObject, Signal

from .app import serve_static, web_root

_float: AxonGUI | None = None


class _Bridge(QObject):
    """控制器跑在工作线程，建窗口必须在 GUI 线程：用信号把活交回去。"""

    request = Signal()


def _base_url() -> str:
    for name in ("float_url",):
        del name
    return serve_static(web_root())[1]


_bridge: _Bridge | None = None


def init_bridge() -> None:
    """在 GUI 线程调用一次（create_app 里）。"""
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()
        _bridge.request.connect(_toggle_impl)


def _toggle_impl() -> None:
    _toggle_on_gui_thread()


def toggle(*, always_on_top: bool = True) -> dict[str, Any]:
    """开/关浮窗，返回切换后的目标状态（真正的建窗口在 GUI 线程做）。"""
    if _bridge is not None:
        _bridge.request.emit()
        return {"open": not (_float is not None and _float.isVisible())}
    return _toggle_on_gui_thread(always_on_top=always_on_top)


def _toggle_on_gui_thread(*, always_on_top: bool = True) -> dict[str, Any]:
    """开/关浮窗，返回当前状态。

    只隐藏不销毁：销毁 `QWebEngineView` 会把 Chromium 的析构交给 GC，
    关闭时机一旦落在控制器线程就会 abort（Axon 5.7.3 修过的那个崩溃）。
    隐藏既避开它，再次呼出也快。
    """
    global _float
    if _float is not None:
        visible = _float.isVisible()
        _float.setVisible(not visible)
        return {"open": not visible}
    _, base = serve_static(web_root())
    window = AxonGUI("float", base + "#/float", {"crash_recovery": "reload"})
    window.setWindowTitle("AxonOps · 对话")
    if always_on_top:
        from PySide6.QtCore import Qt

        window.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    window.resize(420, 560)
    screen = window.screen()
    if screen is not None:
        area = screen.availableGeometry()
        window.move(area.right() - 440, area.bottom() - 600)
    window.show()
    _float = window
    return {"open": True}


def state() -> dict[str, Any]:
    return {"open": _float is not None and _float.isVisible()}


def close_if_open() -> None:
    global _float
    if _float is not None:
        _float.close()
        _float = None
