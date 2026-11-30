"""终端编码验收：真窗口 + 真 pty + 真 GBK 字节。

为什么单开一个脚本：`pytest` 只能测纯函数（`web/src/encoding.ts` 的解码、
`RawRing` 的裁剪），测不到「设备吐 GBK 字节 → 界面切到 GBK → 看到中文」
这条链路；而这条链路正是用户会踩的那条。

用法：`.venv/bin/python tools/accept_terminal_encoding.py`（退出码 0 表示通过）。
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _js_raw, _wait

GBK_TEXT = "中文"
# 让 shell 里跑的这个 Python 进程把 GBK 字节直接写到 pty——它不经过终端的
# 编码设置，所以正是「设备发来的原始字节」那种情形。
EMIT = 'python3 -c "import sys;sys.stdout.buffer.write(bytes([0xd6,0xd0,0xce,0xc4]))"\r'


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    view_module = importlib.import_module("axonops.app")
    view = view_module.main(block=False)
    deadline = time.time() + 20
    while time.time() < deadline and not _js(app, view, "!!document.querySelector('[data-region]')", 1.0):
        app.processEvents()
        time.sleep(0.05)

    ok = False
    detail = ""
    try:
        opened = _call(app, view, "terminal", "open", ["enc", 100, 30])
        if not isinstance(opened, dict) or not opened.get("ok"):
            raise RuntimeError(f"terminal.open 失败：{opened}")
        _js_raw(app, view, "window.__termText=''", 2.0)
        _call(app, view, "terminal", "write", ["enc", EMIT])
        # 先等字节到（此时按 UTF-8 显示，应该是乱码），再切 GBK。
        if not _wait(app, view, "(window.__termText||'').length > 0", 20.0):
            raise RuntimeError("20 秒内没有任何终端输出")
        before = str(_js(app, view, "window.__termText", 2.0))
        if GBK_TEXT in before:
            raise RuntimeError(f"切编码之前就已经出现中文：{before!r}")
        _js_raw(app, view, "window.__setEncoding('gbk')", 2.0)
        if not _wait(app, view, f"(window.__termText||'').includes({GBK_TEXT!r})", 20.0):
            after = _js(app, view, "window.__termText", 2.0)
            raise RuntimeError(f"切到 GBK 后仍没看到「{GBK_TEXT}」；当前文本={after!r}")
        after = _js(app, view, "window.__termText", 2.0)
        ok = True
        detail = f"切前无中文（乱码），切后含中文=True，长度={len(str(after))}"
        _call(app, view, "terminal", "close", ["enc"])
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  终端 GBK 解码（真 pty）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
