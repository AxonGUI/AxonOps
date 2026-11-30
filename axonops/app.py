"""AxonOps 主程序：一个窗口，三区（设备 / 记录 / AI）。

窗口只有一层：左侧设备与连接，中间终端与记录，右侧 AI。浮窗是第二个顶层窗口，
不在这里创建（见 docs/13-float-window.md）；M0 只保证主窗口与三区骨架。
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import sys
import threading
from pathlib import Path
from typing import Any

from axon import AxonGUI

_STATIC_ATTR = "_axonops_static"

WEB = "main"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """窗口程序里 ``sys.stderr`` 可能是 None（PyInstaller windowed），日志必须静音。

    默认的 ``log_message`` 会写 stderr——打包后每来一个请求就抛 AttributeError，
    表现为页面永远加载不出来（模块文档里踩过这个坑）。
    """

    def log_message(self, format: str, *args: Any) -> None:
        return


def web_root() -> Path:
    """找前端产物：先看 PyInstaller 的解包目录，再看源码树。"""
    candidates: list[Path] = []
    if hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "web" / "dist")
    candidates.append(Path(__file__).resolve().parent.parent / "web" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    raise FileNotFoundError(
        "找不到 web/dist —— 先跑 `npm --prefix web run build`，打包时确认 spec 里带上了它"
    )


def serve_static(root: Path) -> tuple[socketserver.ThreadingTCPServer, str]:
    handler = functools.partial(_QuietHandler, directory=str(root))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, name="axonops-static", daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"


_view: Any = None


def _install_hotkey(view: Any) -> None:
    """Ctrl+Alt+A 呼出/收起浮窗。"""
    from PySide6.QtGui import QKeySequence, QShortcut

    from . import floatwin

    shortcut = QShortcut(QKeySequence("Ctrl+Alt+A"), view)
    shortcut.activated.connect(lambda: floatwin.toggle())
    view._axonops_hotkey = shortcut


def create_app(*, show: bool = True, size: tuple[int, int] = (1280, 800)) -> AxonGUI:
    """建窗口、挂控制器、起静态服务。控制器必须在建窗口前 import（装饰器注册）。"""
    import axonops.ai.controller
    import axonops.connections.controller
    import axonops.float_controller
    import axonops.net.controller
    import axonops.plugins.controller
    import axonops.record.controller
    import axonops.terminal.controller
    import axonops.testing.controller
    import axonops.transfer_controller  # noqa: F401 - 注册 transfer 控制器

    httpd, url = serve_static(web_root())
    view = AxonGUI(WEB, url, {"crash_recovery": "reload"})
    global _view
    _view = view
    view.resize(*size)
    from . import floatwin

    floatwin.init_bridge()
    view.setWindowTitle("AxonOps")
    from .welcome import maybe_show

    icon = Path(__file__).resolve().parent / "assets" / "icon.png"
    if icon.is_file():
        from PySide6.QtGui import QIcon

        view.setWindowIcon(QIcon(str(icon)))
    if show:
        maybe_show(view)
    _install_hotkey(view)
    setattr(view, _STATIC_ATTR, httpd)  # 保活：关窗时 shutdown
    if show:
        view.show()
    return view


def main(block: bool = True) -> AxonGUI:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    view = create_app()
    if block:
        try:
            app.exec()
        finally:
            view.close()
            httpd = getattr(view, _STATIC_ATTR, None)
            if httpd is not None:
                httpd.shutdown()
    return view
