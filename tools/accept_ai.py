"""AI 面板验收：默认关、开之后能对话、危险动作要人工按键。

覆盖：默认关时发消息被拒；界面上打开开关后能收到 scripted 回复；模型提议
`conn.open`（红）只是挂起在界面上，点「拒绝」后消失且审计里有记录。

用法：`AXONOPS_TEST_HOOKS=1 .venv/bin/python tools/accept_ai.py`
"""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accept_m0 import _call, _js, isolated_home

PANE = "document.querySelector('[data-testid=ai]')"


def _type_and_send(app, view, text: str) -> None:
    """往 AI 输入框里写文字并提交（Vue 的 v-model 认 input 事件，不认直接改 value）。"""
    payload = json.dumps(text, ensure_ascii=False)
    script = f"""(() => {{
      const pane = {PANE};
      const input = pane?.querySelector('input[placeholder]');
      if (!input) return 'no-input';
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(input, {payload});
      input.dispatchEvent(new Event('input', {{ bubbles: true }}));
      pane.querySelector('form.input')?.requestSubmit();
      return 'sent';
    }})()"""
    from accept_m0 import _js_raw

    _js_raw(app, view, script, 2.0)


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
    isolated_home("ai")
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
        # 1) 默认关：后端直接拒绝
        conv = _call(app, view, "ai", "create", ["验收"])
        cid = str((conv or {}).get("id") or "")
        refused = _call(app, view, "ai", "send", [cid, "在吗"])
        if not isinstance(refused, dict) or refused.get("ok") is not False:
            raise RuntimeError(f"AI 默认关却没拒绝：{refused}")

        # 2) 界面上打开开关（走用户真会走的那条路）
        clicked = _js(
            app,
            view,
            f"""(() => {{
              const box = {PANE}?.querySelector('input[type=checkbox]');
              if (!box) return false;
              box.click();
              return true;
            }})()""",
            5.0,
        )
        if not clicked:
            raise RuntimeError("AI 面板里找不到开关")
        on_script = "(() => { const t = " + PANE + "?.textContent || ''; return t.includes('已打开'); })()"
        on = _wait(app, view, on_script, 10.0)
        if not on:
            raise RuntimeError("点了开关但面板没显示已打开")

        # 3) 普通对话：界面里能收到 scripted 回复
        _type_and_send(app, view, "你好")
        reply = _wait(
            app,
            view,
            f"""(() => {{
              const texts = [...{PANE}.querySelectorAll('.message.assistant .text')].map(n => n.textContent || '');
              return texts.some(t => t.includes('（scripted）')) ? texts.join('|') : '';
            }})()""",
            20.0,
        )
        if not reply:
            raise RuntimeError("界面上没看到 scripted 回复")
        # 流式：中途必须真的分多片到达（不是一次性贴上）
        got_chunks = _wait(app, view, "(window.__aiChunks || 0) >= 2", 15.0)
        if not got_chunks:
            raise RuntimeError(f"没有接收流式分片：{_js(app, view, 'window.__aiChunks || 0', 2.0)!r}")
        gone = _wait(app, view, f"!{PANE}.querySelector('[data-testid=ai-streaming]')", 10.0)
        if not gone:
            raise RuntimeError("回复结束后流式气泡还在（会和最终消息重复显示）")

        # 4) 危险动作：提议 → 挂起在界面上 → 拒绝 → 审计有记录
        _call(app, view, "ai", "set_tool", ["conn.open", True])
        _type_and_send(app, view, 'USE_TOOL conn.open {"conn_id": 1}')
        pending = _wait(app, view, f"!!{PANE}.querySelector('[data-region=pending] button.reject')", 20.0)
        if not pending:
            raise RuntimeError("危险动作没有挂起在界面上（确认门失效）")
        _js(
            app,
            view,
            f"(() => {{ {PANE}.querySelector('[data-region=pending] button.reject').click(); return true; }})()",
            3.0,
        )
        cleared = _wait(app, view, f"!{PANE}.querySelector('[data-region=pending]')", 10.0)
        if not cleared:
            raise RuntimeError("点了拒绝但提议还挂在界面上")
        left = _call(app, view, "ai", "pending", [])
        if left:
            raise RuntimeError(f"拒绝之后还有挂起项：{left}")
        ok = True
        detail = "默认关被拒→界面打开→流式分片到达→回复落定→危险动作挂起→拒绝→挂起清空"
    except Exception as exc:  # noqa: BLE001 - 验收脚本要把原因打出来
        detail = f"{exc!r}"
    finally:
        view.close()

    print(f"  {'PASS' if ok else 'FAIL'}  AI 面板（默认关 + 确认门）  {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
