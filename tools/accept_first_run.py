"""首启引导验收：第一次打开弹说明框、写了标记；第二次不再弹。

用法：`.venv/bin/python tools/accept_first_run.py`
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


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    home = Path(tempfile.mkdtemp(prefix="axonops-firstrun-"))
    os.environ["AXONOPS_HOME"] = str(home)
    os.environ.pop("AXONOPS_SKIP_WELCOME", None)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QLabel

    app = QApplication.instance() or QApplication(sys.argv)
    seen: list[dict[str, object]] = []

    def poke() -> None:
        for widget in app.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible() and widget.windowTitle():
                texts = [label.text() for label in widget.findChildren(QLabel)]
                seen.append({"title": widget.windowTitle(), "texts": texts})
                widget.accept()
                return
        QTimer.singleShot(150, poke)

    QTimer.singleShot(400, poke)
    view = importlib.import_module("axonops.app").create_app(show=True)
    deadline = time.time() + 15
    while time.time() < deadline and not seen:
        app.processEvents()
        time.sleep(0.05)

    ok = False
    detail = ""
    try:
        if not seen:
            raise RuntimeError("第一次启动没有弹说明框")
        entry = seen[0]
        blob = " ".join(str(text) for text in entry["texts"])  # type: ignore[union-attr]
        if str(home) not in blob:
            raise RuntimeError("说明框里没有真实数据目录")
        if "签名" not in blob:
            raise RuntimeError("说明框没提未签名会被拦")
        if not (home / "welcomed").is_file():
            raise RuntimeError("关掉说明框后没写标记")
        if view.windowIcon().isNull():
            raise RuntimeError("窗口没有图标")
        view.close()
        app.processEvents()

        # 第二次：不该再弹
        seen.clear()

        def poke_again() -> None:
            for widget in app.topLevelWidgets():
                if isinstance(widget, QDialog) and widget.isVisible() and widget.windowTitle():
                    seen.append({"title": widget.windowTitle()})
                    widget.reject()
                    return
            QTimer.singleShot(120, poke_again)

        QTimer.singleShot(400, poke_again)
        view2 = importlib.import_module("axonops.app").create_app(show=True)
        deadline = time.time() + 5
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.05)
        if seen:
            raise RuntimeError(f"第二次启动又弹了：{seen!r}")
        view2.close()
        ok = True
        detail = f"首次弹出并含数据目录 {home.name}/…、写 welcomed 标记、窗口有图标；第二次不再弹"
    except Exception as exc:  # noqa: BLE001
        detail = f"{exc!r}"
    finally:
        with contextlib.suppress(Exception):
            view.close()
        shutil.rmtree(home, ignore_errors=True)

    print(f"  {'PASS' if ok else 'FAIL'}  首启引导  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
