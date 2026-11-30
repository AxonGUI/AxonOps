"""M0 验收脚本（先写红，再实现到绿）。

用法：`.venv/bin/python tools/accept_m0.py`，退出码 0 表示 M0 完成。
它不是测试套件的一部分：这里只回答「M0 的功能有没有真的能跑起来」，
细节回归在 pytest 里（tests/）。
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def isolated_home(prefix: str) -> Path:
    """给这个验收脚本一个干净的数据目录。

    **别依赖外部 `AXONOPS_HOME`**：CI 里几个验收共用一个 runner.temp 时，前一个脚本
    留下的 `ai_settings.enabled=1` 会让后一个「默认关」的断言静默失效（本地跑更糟——
    会直接用开发者真实的 ~/.local/share/AxonOps）。这里一律新建。
    """
    home = Path(tempfile.mkdtemp(prefix=f"axonops-{prefix}-"))
    os.environ["AXONOPS_HOME"] = str(home)
    return home


def _js(app: Any, view: Any, script: str, timeout: float = 8.0) -> Any:
    """同步取一次 JS 表达式的值。

    runJavaScript 把数组/对象交给 Python 时会变成空字符串（PySide6 6.11 的
    序列化限制），所以统一走 JSON.stringify —— 返回值一定是一个能解析的字符串。
    """
    import json

    wrapped = f"JSON.stringify(({script}))"
    box: dict[str, Any] = {}
    view.page().runJavaScript(wrapped, 0, lambda value: box.setdefault("value", value))
    deadline = time.time() + timeout
    while "value" not in box and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    raw = box.get("value")
    if not isinstance(raw, str):
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _js_raw(app: Any, view: Any, script: str, timeout: float = 5.0) -> Any:
    """执行一段语句（不套 JSON.stringify），返回原始字符串。"""
    box: dict[str, Any] = {}
    view.page().runJavaScript(script, 0, lambda value: box.setdefault("value", value))
    deadline = time.time() + timeout
    while "value" not in box and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    return box.get("value")


def _wait(app: Any, view: Any, expr: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _js(app, view, expr, 2.0):
            return True
        app.processEvents()
        time.sleep(0.05)
    return False


def _call(app: Any, view: Any, controller: str, func: str, args: list[Any], timeout: float = 20.0) -> Any:
    """从页面里发起一次 Axon 调用（Python→JS 方向，走真 WebChannel）。"""
    import json

    script = (
        "window.__axResult=null;window.__ax("
        + json.dumps(controller) + "," + json.dumps(func) + "," + json.dumps(args) + ")"
    )
    _js_raw(app, view, script, 2.0)
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = _js(app, view, "window.__axResult", 2.0)
        if isinstance(result, dict) and result.get("done"):
            if not result.get("ok"):
                raise RuntimeError(str(result.get("error")))
            return result.get("value")
        app.processEvents()
        time.sleep(0.05)
    raise TimeoutError(f"{controller}.{func} 没有回包")


def check_package() -> Check:
    try:
        importlib.import_module("axonops")
    except ModuleNotFoundError:
        return Check("axonops 包可导入", False, "未实现：axonops/__init__.py")
    return Check("axonops 包可导入", True, "-")


def check_window(app: Any, view: Any) -> Check:
    handle = view.windowHandle()
    visible = bool(view.isVisible()) and bool(handle is not None and handle.isExposed())
    return Check("主窗口可见", visible, f"isVisible={view.isVisible()} handle={handle is not None}")


def check_regions(app: Any, view: Any) -> Check:
    regions = _js(app, view, "Array.from(document.querySelectorAll('[data-region]')).map(e=>e.dataset.region)")
    if not isinstance(regions, list):
        return Check("三区骨架（设备/记录/AI）", False, "页面没有渲染出来")
    missing = {"devices", "center", "ai"} - {str(r) for r in regions}
    return Check("三区骨架（设备/记录/AI）", not missing, f"regions={regions} missing={sorted(missing)}")


def check_local_terminal(app: Any, view: Any) -> Check:
    try:
        opened = _call(app, view, "terminal", "open", ["m0", 80, 24])
        if not isinstance(opened, dict) or not opened.get("ok"):
            return Check("本地终端能跑 echo 并回显", False, f"open 失败：{opened}")
        _call(app, view, "terminal", "write", ["m0", "echo axon-m0\r"])
        saw = _wait(app, view, "(window.__termText||'').includes('axon-m0')", 20.0)
        stats = _call(app, view, "terminal", "stats", ["m0"])
        detail = f"stats={stats}"
        _call(app, view, "terminal", "close", ["m0"])
        return Check("本地终端能跑 echo 并回显", bool(saw), detail if saw else "20 秒内没看到回显")
    except Exception as exc:  # noqa: BLE001 - 验收脚本要打印原因
        return Check("本地终端能跑 echo 并回显", False, f"{exc!r}")


def check_doc_roundtrip(app: Any, view: Any) -> Check:
    html = "<h1>M0</h1><p>新建 → 保存 → 重开</p>"
    try:
        created = _call(app, view, "doc", "create", ["M0 记录"])
        if not isinstance(created, dict) or not created.get("ok"):
            return Check(".mdoc 新建 → 保存 → 重开一致", False, f"create 失败：{created}")
        doc_id = str(created["id"])
        saved = _call(app, view, "doc", "save", [doc_id, "M0 记录", html])
        if not isinstance(saved, dict) or not saved.get("ok"):
            return Check(".mdoc 新建 → 保存 → 重开一致", False, f"save 失败：{saved}")
        loaded = _call(app, view, "doc", "open", [doc_id])
        if not isinstance(loaded, dict) or not loaded.get("ok"):
            return Check(".mdoc 新建 → 保存 → 重开一致", False, f"open 失败：{loaded}")
        same = loaded.get("html") == html
        _call(app, view, "doc", "delete", [doc_id])
        return Check(
            ".mdoc 新建 → 保存 → 重开一致",
            bool(same),
            "内容一致" if same else f"不一致：{loaded.get('html')!r}",
        )
    except Exception as exc:  # noqa: BLE001
        return Check(".mdoc 新建 → 保存 → 重开一致", False, f"{exc!r}")


def main() -> int:
    # Windows 控制台默认 cp1252，打印中文检查名会 UnicodeEncodeError
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # CI/容器里以 root 跑，Chromium 的 sandbox 起不来；验收只在本地跑，关掉即可
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    checks: list[Check] = [check_package()]
    try:
        view_module = importlib.import_module("axonops.app")
    except ModuleNotFoundError:
        checks += [
            Check("主窗口可见", False, "未实现：axonops/app.py"),
            Check("三区骨架（设备/记录/AI）", False, "未实现"),
            Check("本地终端能跑 echo 并回显", False, "未实现"),
            Check(".mdoc 新建 → 保存 → 重开一致", False, "未实现"),
        ]
    else:
        view = view_module.main(block=False)
        # 等首屏 JS 跑起来（输出来得及由 _wait 兜底）
        deadline = time.time() + 20
        while time.time() < deadline and not _js(app, view, "!!document.querySelector('[data-region]')", 1.0):
            app.processEvents()
            time.sleep(0.05)
        checks += [
            check_window(app, view),
            check_regions(app, view),
            check_local_terminal(app, view),
            check_doc_roundtrip(app, view),
        ]
        view.close()

    for c in checks:
        mark = "PASS" if c.ok else "TODO"
        print(f"[{mark}] {c.name}" + ("" if c.ok else f"  —— {c.detail}"))
    done = sum(1 for c in checks if c.ok)
    print(f"\nM0 进度：{done}/{len(checks)}")
    return 0 if done == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
