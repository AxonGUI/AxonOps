"""终端编码验收：真窗口 + 真 WebChannel + 真 GBK 字节。

为什么用注入而不是在 shell 里跑命令：Windows 没有假串口，cmd 里也没有可靠
的方式吐任意字节；而这条链路要证明的是「原始字节 → 界面解码 → 切换后重放」，
字节从哪来不影响结论。注入走的是和读线程同一个缓冲与合帧路径
（`TerminalSession.inject` 只是 `_buf.extend`），所以除了 pty 那一段，
其余都是真的。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_terminal_encoding.py`
"""

from __future__ import annotations

import base64
import contextlib
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _js_raw, _wait, isolated_home

GBK_TEXT = "中文"
GBK_BYTES = bytes([0xD6, 0xD0, 0xCE, 0xC4])  # 「中文」的 GBK 编码


def main() -> int:
    isolated_home("terminal_encoding")
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ.setdefault("AXONOPS_TEST_HOOKS", "1")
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
        payload = base64.b64encode(GBK_BYTES).decode("ascii")
        injected = _call(app, view, "terminal", "inject", ["enc", payload])
        if not isinstance(injected, dict) or not injected.get("ok"):
            raise RuntimeError(f"inject 失败：{injected}")
        if not _wait(app, view, "(window.__termText||'').length > 0", 10.0):
            raise RuntimeError("注入后 10 秒内没有收到 term:data")
        before = str(_js(app, view, "window.__termText", 2.0))
        if GBK_TEXT in before:
            raise RuntimeError(f"还没切编码就出现了中文，判据无效：{before!r}")
        if "\ufffd" not in before:
            raise RuntimeError(f"按 UTF-8 解 GBK 字节应出现替换字符，实际={before!r}")
        _js_raw(app, view, "window.__setEncoding('gbk')", 2.0)
        if not _wait(app, view, f"(window.__termText||'').includes({GBK_TEXT!r})", 10.0):
            after = _js(app, view, "window.__termText", 2.0)
            raise RuntimeError(f"切到 GBK 后仍没看到「{GBK_TEXT}」；当前={after!r}")
        _js_raw(app, view, "window.__setEncoding('utf-8')", 2.0)
        if not _wait(app, view, "!(window.__termText||'').includes('\\u4e2d')", 10.0):
            raise RuntimeError("切回 UTF-8 后文本没有跟着重放回乱码")
        ok = True
        detail = "UTF-8 下是替换字符 → 切 GBK 见中文 → 切回 UTF-8 回到替换字符"
        _call(app, view, "terminal", "close", ["enc"])
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  终端 GBK 解码（真通道注入）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
