"""终端搜索验收：注入一段输出，断言搜得到 / 搜不到。

`@xterm/addon-search` 只在有 DOM 的地方跑，Node 单测覆盖不到；这里用真窗口，
先验证「搜不到不在屏上的串」，再验证「刚注入的串能搜到」，以及 GBK 解码之后
中文也能搜到（搜索匹配的是屏幕上显示的文字，不是原始字节）。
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

MARKER = "AXONOPS-SEARCH-7319"
GBK_BYTES = bytes([0xD6, 0xD0, 0xCE, 0xC4])  # 「中文」
SESSION = "local"


def main() -> int:
    isolated_home("terminal_search")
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
    try:
        # 用面板自己的会话（App 默认会开一个本地终端）：TerminalPane 只订阅
        # 自己的 session，另开一个 id 的话注入的数据它收不到。
        opened = _call(app, view, "terminal", "open", [SESSION, 100, 30])
        if not isinstance(opened, dict) or not opened.get("ok"):
            raise RuntimeError(f"terminal.open 失败：{opened}")
        _js_raw(app, view, "window.__termText=''", 2.0)
        payload = base64.b64encode((MARKER + "\r\n").encode("utf-8")).decode("ascii")
        if not (_call(app, view, "terminal", "inject", [SESSION, payload]) or {}).get("ok"):
            raise RuntimeError("inject 失败")
        if not _wait(app, view, f"(window.__termText||'').includes({MARKER!r})", 10.0):
            raise RuntimeError("注入的文本没有出现在 __termText 里")

        missing = _js(app, view, "__termSearch('AGENT-NOT-PRESENT-42')", 5.0)
        if missing is not False:
            raise RuntimeError(f"搜一个不存在的串不该命中，实际={missing!r}")
        found = _js(app, view, f"__termSearch({MARKER!r})", 5.0)
        if found is not True:
            raise RuntimeError(f"搜刚注入的串应该命中，实际={found!r}")

        # GBK：解码之后再搜中文
        _js_raw(app, view, "window.__setEncoding('gbk')", 2.0)
        payload = base64.b64encode(GBK_BYTES).decode("ascii")
        _call(app, view, "terminal", "inject", [SESSION, payload])
        if not _wait(app, view, "(window.__termText||'').includes('中文')", 10.0):
            raise RuntimeError("切 GBK 后没有出现中文")
        zh = _js(app, view, "__termSearch('中文')", 5.0)
        if zh is not True:
            raise RuntimeError(f"GBK 解码后的中文应该能搜到，实际={zh!r}")
        ok = True
        detail = "搜不到不存在的串；搜得到注入的串；GBK 解码后中文也能搜到"

    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  终端搜索（真窗口）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
