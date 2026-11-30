"""运行中心验收：真窗口 + 真子进程。

覆盖：排队/运行中的条目出现在历史接口里、抽屉能打开并显示脚本名、
取消正在跑的运行会记成「已取消」（不是「失败」）、摘要落盘到 runs.json。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_run_center.py`
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _wait, isolated_home

SCRIPT = "accept_sleepy"
CODE = """import time


def test_sleeps():
    time.sleep(6)
    assert True
"""


def main() -> int:
    isolated_home("run_center")
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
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
    run_id = ""
    try:
        wrote = _call(app, view, "testing", "write_script", [SCRIPT, CODE])
        if not isinstance(wrote, dict) or not wrote.get("ok"):
            raise RuntimeError(f"写脚本失败：{wrote}")
        started = _call(app, view, "testing", "run", [SCRIPT, "{}", 120])
        if not isinstance(started, dict) or not started.get("ok"):
            raise RuntimeError(f"提交运行失败：{started}")
        run_id = str(started["run_id"])

        def state_of(rid: str) -> str:
            items = _call(app, view, "testing", "history", [20]) or []
            for item in items:
                if item.get("run_id") == rid:
                    return str(item.get("state"))
            return ""

        deadline = time.time() + 15
        while time.time() < deadline and state_of(run_id) not in ("queued", "running"):
            app.processEvents()
            time.sleep(0.1)
        first = state_of(run_id)
        if first not in ("queued", "running"):
            raise RuntimeError(f"运行没有出现在历史里，当前={first!r}")

        _js(app, view, "window.__openRunCenter()", 3.0)
        shown = _wait(app, view, "!!document.querySelector('[data-testid=run-drawer]')", 8.0)
        text = str(_js(app, view, "document.querySelector('[data-testid=run-drawer]')?.innerText||''", 3.0))
        if not shown or SCRIPT not in text:
            raise RuntimeError(f"抽屉没打开或没显示脚本名：shown={shown} text={text[:120]!r}")

        cancelled = _call(app, view, "testing", "cancel", [run_id])
        if not isinstance(cancelled, dict) or not cancelled.get("ok"):
            raise RuntimeError(f"取消失败：{cancelled}")
        deadline = time.time() + 20
        while time.time() < deadline and state_of(run_id) != "cancelled":
            app.processEvents()
            time.sleep(0.1)
        final = state_of(run_id)
        if final != "cancelled":
            raise RuntimeError(f"取消后状态应为 cancelled，实际={final!r}")

        journal = Path(os.environ.get("AXONOPS_HOME", "")) / "runs.json"
        saved = journal.is_file() and run_id in journal.read_text(encoding="utf-8")
        if not saved:
            raise RuntimeError(f"摘要没有落盘：{journal}")
        ok = True
        detail = f"运行中→抽屉显示 {SCRIPT}→取消→cancelled→已落盘"
        _call(app, view, "testing", "write_script", [SCRIPT, ""])
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  运行中心（真子进程 + 抽屉）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
