"""记录页版本历史验收：真窗口 + 真保存。

覆盖：保存两次后出现历史版本、历史与当前能算出 diff、恢复旧版本后内容回到旧版、
恢复本身也进历史（所以恢复能再被恢复）。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_record_diff.py`
"""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, _js_raw, isolated_home

V1 = "<p>第一行</p><p>第二行</p>"
T1 = "第一行\n第二行"
V2 = "<p>第一行</p><p>第二行改</p><p>第三行</p>"
T2 = "第一行\n第二行改\n第三行"


def _wait_state(app, view, pred, timeout: float):
    """轮询页面快照，直到 pred 成立或超时；成立返回快照，否则 None。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = _js(app, view, "window.__recordState?.() ?? null", 1.0)
        if isinstance(snap, dict) and pred(snap):
            return snap
        app.processEvents()
        time.sleep(0.05)
    return None


def main() -> int:
    isolated_home("record_diff")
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
    doc_id = ""
    try:
        created = _call(app, view, "doc", "create", ["版本验收"])
        if not isinstance(created, dict) or not created.get("ok"):
            raise RuntimeError(f"新建失败：{created}")
        doc_id = str(created["id"])
        for html, text in ((V1, T1), (V2, T2)):
            saved = _call(app, view, "doc", "save", [doc_id, "版本验收", html, text])
            if not isinstance(saved, dict) or not saved.get("ok"):
                raise RuntimeError(f"保存失败：{saved}")

        listed = _call(app, view, "doc", "versions", [doc_id])
        versions = listed.get("versions") if isinstance(listed, dict) else None
        if not versions:
            raise RuntimeError(f"没有历史版本：{listed}")

        diff = _call(app, view, "doc", "diff", [doc_id, 0, True])
        if not isinstance(diff, dict) or not diff.get("ok") or not diff.get("changed"):
            raise RuntimeError(f"diff 为空：{diff}")
        text = str(diff["diff"])
        for needle in ("-第二行", "+第二行改", "+第三行"):
            if needle not in text:
                raise RuntimeError(f"diff 里缺 {needle!r}：{text[:200]!r}")

        # 界面上：切到记录页 → 打开这条记录 → 点历史 → 面板里能看到 diff
        _js_raw(app, view, "window.__centerTab('record')", 2.0)
        # 页面里的接口都是 async，runJavaScript 不等 Promise（返回的是 Promise 对象，
        # 序列化后是空），所以只能"发起 + 轮询快照"，不能拿返回值。
        _js_raw(app, view, f"window.__openRecord({doc_id!r})", 1.0)
        state = _wait_state(app, view, lambda snap: snap.get("id") == doc_id, 8.0)
        if not state:
            raise RuntimeError("界面上没能打开这条记录")
        _js_raw(app, view, "window.__openRecordHistory()", 1.0)
        state = _wait_state(app, view, lambda snap: int(snap.get("versions") or 0) >= 1, 8.0)
        if not state:
            raise RuntimeError("界面上历史列表是空的")
        _js_raw(app, view, "window.__pickVersion(0)", 1.0)
        state = _wait_state(app, view, lambda snap: bool(str(snap.get("diff") or "").strip()), 8.0)
        if not state:
            raise RuntimeError("点了历史版本却没有出 diff")
        panel = _js(app, view, "!!document.querySelector('[data-testid=history-panel]')", 5.0)
        shown = str(state.get("diff") or "")
        if not panel:
            raise RuntimeError("历史面板没渲染出来")
        if "第二行改" not in shown:
            raise RuntimeError(f"面板里的 diff 没有变化：{shown[:120]!r}")

        restored = _call(app, view, "doc", "restore", [doc_id, 0])
        if not isinstance(restored, dict) or not restored.get("ok"):
            raise RuntimeError(f"恢复失败：{restored}")
        reopened = _call(app, view, "doc", "open", [doc_id])
        if reopened.get("html") != V1:
            raise RuntimeError(f"恢复后内容不对：{str(reopened.get('html'))[:80]!r}")
        after = _call(app, view, "doc", "versions", [doc_id])
        if len(after.get("versions") or []) <= len(versions):
            raise RuntimeError("恢复本身没有进历史，无法再恢复回去")
        ok = True
        detail = f"两次保存→{len(versions)} 个历史→diff 命中三处→界面面板可见→恢复回 V1→恢复也入历史"
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        if doc_id:
            _call(app, view, "doc", "delete", [doc_id])
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  记录版本历史（真窗口 + 真保存）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
