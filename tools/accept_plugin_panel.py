"""插件面板验收：插件自己往界面上开一块面板。

覆盖：`AxonOps.registerPanel` 注册 → 状态栏出现「插件面板」入口 → 点开后右侧 dock 出现
对应页签 → 面板内容真的是插件绘制的（`[data-testid=hello-panel-body]`）→ 收起后 dock 消失。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_plugin_panel.py`
"""

from __future__ import annotations

import contextlib
import importlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _js, _js_raw

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "plugins" / "hello-panel"


def _wait(app, view, script: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = _js(app, view, script, 1.0)
        if value:
            return value
        app.processEvents()
        time.sleep(0.05)
    return None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    home = Path(tempfile.mkdtemp(prefix="axonops-panel-"))
    plugins = home / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    shutil.copytree(EXAMPLE, plugins / "hello-panel")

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

    ok = True

    def check(name: str, passed: bool, detail: object = "") -> None:
        nonlocal ok
        ok = ok and passed
        print(("PASS  " if passed else "FAIL  ") + name + ("" if detail == "" else f"  {detail}"))

    # 插件脚本是页面加载后经通道取回来再执行的，可能比「页面就绪」晚一拍；
    # 等的是「hello 已注册」这个布尔，不能等 JSON 字符串（"[]" 也是真值）
    _wait(app, view, "window.__pluginPanels().some(p=>p.id==='hello')")
    panels = _js(app, view, "JSON.stringify(window.__pluginPanels().map(p=>p.id))", 2.0) or "[]"
    check("页面里注册了插件面板", "hello" in panels, panels)

    btn = _js(app, view, "!!document.querySelector('[data-testid=btn-plugin-panels]')", 2.0)
    check("状态栏出现「插件面板」入口", bool(btn))

    _js_raw(app, view, "window.__openPluginPanels('hello')")
    opened = _wait(app, view, "!!document.querySelector('[data-testid=plugin-panel-dock]')")
    check("点开后 dock 出现", bool(opened))

    tab = _js(app, view, "JSON.stringify((document.querySelector('[data-testid=panel-tab-hello]')||{}).textContent)", 2.0)
    check("页签标题来自插件", "示例面板" in (tab or ""), tab)

    body = _wait(app, view, "JSON.stringify((document.querySelector('[data-testid=hello-panel-body]')||{}).textContent)")
    check("面板内容由插件绘制", "hello-panel" in (body or ""), body)

    _js_raw(app, view, "document.querySelector('[data-testid=panel-close]').click()")
    time.sleep(0.2)
    closed = _js(app, view, "!!document.querySelector('[data-testid=plugin-panel-dock]')", 2.0)
    check("收起后 dock 消失", not closed)

    view.close()
    app.processEvents()
    print("RESULT", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
