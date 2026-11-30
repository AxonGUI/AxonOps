"""插件 Web 渲染器验收：装一个真插件，记录页里的块真的被它装饰。

覆盖：插件目录里的 renderer.js 被读出来、在页面里执行、注册到 `AxonOps.registerRichBlock`；
插入一个 `note` 块后，外壳上出现插件加的「笔记」徽标；没有注册渲染器的 kind 不显示标题栏。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_plugin_renderer.py`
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

from accept_m0 import _call, _js, _js_raw

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "plugins" / "pretty-note"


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
    home = Path(tempfile.mkdtemp(prefix="axonops-rich-"))
    plugins = home / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    shutil.copytree(EXAMPLE, plugins / "pretty-note")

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

    ok = False
    detail = ""
    doc_id = ""
    try:
        scripts = _call(app, view, "plugin", "web_scripts", [])
        if not isinstance(scripts, list) or not scripts:
            raise RuntimeError(f"没读到插件的 renderer.js：{scripts!r}")
        if "registerRichBlock" not in str(scripts[0].get("source")):
            raise RuntimeError("读到的源码里没有注册调用")

        created = _call(app, view, "doc", "create", ["渲染器验收"])
        doc_id = str((created or {}).get("id") or "")
        _js_raw(app, view, "window.__centerTab('record')", 1.0)
        _js_raw(app, view, f"window.__openRecord({doc_id!r})", 1.0)
        _wait(app, view, f"(window.__recordState?.()?.id === {doc_id!r})", 10.0)

        registered = _wait(app, view, "(window.AxonOps?.listRichBlocks?.() || []).includes('note')", 10.0)
        if not registered:
            raise RuntimeError("页面里没有注册 note 渲染器（插件脚本没执行？）")

        _js_raw(app, view, "window.__recordInsertBlock('note', '这是一段笔记')", 3.0)
        badge = _wait(
            app,
            view,
            "(() => { const b = document.querySelector('[data-plugin=pretty-note]'); return b ? (b.textContent || '') : ''; })()",
            10.0,
        )
        if not badge:
            raise RuntimeError("note 块上没有出现插件加的徽标")
        if "笔记" not in str(badge):
            raise RuntimeError(f"徽标内容不对：{badge!r}")

        # 没注册渲染器的 kind：外壳的标题栏必须是隐藏的，不能留一条空白横条
        _js_raw(app, view, "window.__recordInsertBlock('output', '普通输出')", 3.0)
        heads = _js(
            app,
            view,
            "(() => [...document.querySelectorAll('.axon-block-wrap')].map(w => [w.dataset.kind, !!w.querySelector('.axon-block-head')?.hidden]))()",
            5.0,
        )
        if not isinstance(heads, list) or len(heads) < 2:
            raise RuntimeError(f"块外壳数量不对：{heads!r}")
        by_kind = {str(item[0]): bool(item[1]) for item in heads if isinstance(item, list)}
        if not by_kind.get("output", False):
            raise RuntimeError("没有渲染器的块也显示了标题栏")
        ok = True
        detail = "读到 renderer.js→页面注册 note→插入 note 块出现「笔记」徽标→无渲染器的块标题栏隐藏"
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        if doc_id:
            _call(app, view, "doc", "delete", [doc_id])
        view.close()
        shutil.rmtree(home, ignore_errors=True)

    print(f"  {'PASS' if ok else 'FAIL'}  插件 Web 渲染器（真插件 + 真块）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
