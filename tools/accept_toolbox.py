"""网络工具箱验收：端口扫描（真监听端口）与会话流量（真终端字节）。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_toolbox.py`
"""

from __future__ import annotations

import contextlib
import importlib
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _js_raw


def _listener() -> tuple[socket.socket, int]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(8)

    def accept_forever() -> None:
        # 端口扫描只关心「开/关」，不握手；server 关闭后 accept 抛 OSError 就退出线程，
        # 否则 Windows 上会把 WinError 10038 打进日志（看着像失败，其实不是）
        while True:
            try:
                conn, _addr = server.accept()
            except OSError:
                return
            conn.close()

    threading.Thread(target=accept_forever, daemon=True).start()
    return server, int(server.getsockname()[1])


def _wait(app, view, script: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = _js(app, view, script, 1.5)
        if value:
            return value
        app.processEvents()
        time.sleep(0.05)
    return None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    home = Path(tempfile.mkdtemp(prefix="axonops-toolbox-"))
    os.environ["AXONOPS_HOME"] = str(home)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ["AXONOPS_SKIP_WELCOME"] = "1"
    os.environ["AXONOPS_TEST_HOOKS"] = "1"
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    view = importlib.import_module("axonops.app").main(block=False)
    _wait(app, view, "!!document.querySelector('[data-region]')")

    server, port = _listener()
    session = ""
    ok = False
    detail = ""
    try:
        closed = port + 1 if port < 65000 else port - 1

        # 参数不合法时给一句人话，不是异常栈
        bad = _call(app, view, "net", "scan", ["127.0.0.1", "1-300"])
        if not isinstance(bad, dict) or "error" not in bad:
            raise RuntimeError(f"端口超限没有报错：{bad!r}")

        _js_raw(app, view, "window.__openToolbox('scan')", 2.0)
        _js_raw(
            app,
            view,
            "(() => { const i = document.querySelector('[data-testid=scan-host]');"
            " i.value = '127.0.0.1'; i.dispatchEvent(new Event('input', { bubbles: true }));"
            f" const p = document.querySelector('[data-testid=scan-ports]'); p.value = '{port},{closed}';"
            " p.dispatchEvent(new Event('input', { bubbles: true }));"
            " document.querySelector('[data-testid=scan-run]').click(); return 'clicked'; })()",
            3.0,
        )
        table = _wait(
            app,
            view,
            "(() => { const t = document.querySelector('[data-testid=scan-result]');"
            " if (!t) return ''; return t.innerText.replace(/\\s+/g, ' '); })()",
            25.0,
        )
        if not table:
            raise RuntimeError("界面没出扫描结果")
        text = str(table)
        if "开放" not in text or "关闭" not in text:
            raise RuntimeError(f"扫描结果不完整：{text[:80]}")

        # 会话流量：开一个本地会话，敲一条命令，看上下行都动了
        opened = _call(app, view, "terminal", "open", ["toolbox-probe"])
        session = "toolbox-probe"
        if not isinstance(opened, dict) or not opened.get("ok", True):
            raise RuntimeError(f"开本地会话失败：{opened!r}")
        _call(app, view, "terminal", "write", [session, "echo traffic-probe\r"])
        traffic = _call(app, view, "net", "traffic", [])
        probe = next((row for row in traffic if row.get("session") == session), None)  # type: ignore[union-attr]
        if probe is None:
            raise RuntimeError(f"流量表里没有这个会话：{traffic!r}")
        if int(probe.get("bytes_out", 0)) <= 0 or int(probe.get("bytes_in", 0)) <= 0:
            raise RuntimeError(f"字节数没动：{probe!r}")
        _js_raw(app, view, "window.__openToolbox('traffic')", 2.0)
        # 表里先只有 local 那一行——必须等到目标会话出现，不能拿「非空」当就绪
        shown = _wait(
            app,
            view,
            "(() => { const t = document.querySelector('[data-testid=traffic-table]');"
            f" return t && t.innerText.includes({session!r}) ? t.innerText : ''; }})()",
            15.0,
        )
        if not shown:
            raise RuntimeError(f"流量表里一直没出现 {session}（backend 有，界面没刷出来）")
        ok = True
        detail = (
            f"扫 {port}(开)/{closed}(关) → 表格 开放+关闭；"
            f"本地会话 下行 {probe.get('bytes_out')}B 上行 {probe.get('bytes_in')}B 且表格可见；超限参数返回人话错误"
        )
    except Exception as exc:  # noqa: BLE001
        detail = f"{exc!r}"
    finally:
        if session:
            _call(app, view, "terminal", "close", [session])
        server.close()
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  网络工具箱  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
