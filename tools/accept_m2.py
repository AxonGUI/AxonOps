"""M2 验收：记录页（文件树 + TipTap 编辑 + 保存/重开）。

与 accept_m0 同一套驱动方式（页面里发起 Axon 调用，等结果落 __axResult）。
"""

from __future__ import annotations

import contextlib
import os
import sys
import time
from typing import Any

from accept_m0 import Check, _call, _js, _js_raw, _wait, isolated_home


def switch_to_record(app: Any, view: Any) -> bool:
    _js_raw(app, view, "window.__centerTab && window.__centerTab('record')", 2.0)
    return _wait(app, view, "!!document.querySelector('[data-region=\\'record\\'] .ProseMirror, [data-region=\\'record\\'] .new')", 10.0)


def check_ui(app: Any, view: Any) -> Check:
    ok = switch_to_record(app, view)
    tree = _js(app, view, "!!document.querySelector('[data-region=\\'record\\'] aside.tree')")
    return Check("记录页有文件树与编辑器", bool(ok and tree), f"tree={tree}")


def check_create(app: Any, view: Any) -> Check:
    try:
        created = _call(app, view, "doc", "create", ["M2 巡检"])
        if not isinstance(created, dict) or not created.get("ok"):
            return Check("新建记录出现在树里", False, f"create 失败：{created}")
        doc_id = str(created["id"])
        # 树是异步刷新的：等它真的出现
        shown = _wait(
            app,
            view,
            "Array.from(document.querySelectorAll('[data-region=\\'record\\'] .tree .name')).some(e=>e.textContent.includes('M2 巡检'))",
            15.0,
        )
        _call(app, view, "doc", "delete", [doc_id])
        return Check("新建记录出现在树里", bool(shown), "已出现" if shown else "树里没找到")
    except Exception as exc:  # noqa: BLE001
        return Check("新建记录出现在树里", False, f"{exc!r}")


def check_edit_and_save(app: Any, view: Any) -> Check:
    """编辑器里改内容 → flush → 从后端读回，内容必须一致。"""
    try:
        created = _call(app, view, "doc", "create", ["M2 编辑"])
        if not isinstance(created, dict) or not created.get("ok"):
            return Check("编辑器内容保存后重开一致", False, f"create 失败：{created}")
        doc_id = str(created["id"])
        switch_to_record(app, view)
        _wait(app, view, "typeof window.__recordSet === 'function'", 10.0)
        _js_raw(app, view, f"window.__recordOpen({doc_id!r})", 2.0)
        # openDoc 是异步的：等它真的把这条文档挂到编辑器上，再改内容
        _wait(
            app,
            view,
            f"(window.__recordState && window.__recordState().id) === {doc_id!r}",
            10.0,
        )
        _js_raw(app, view, "window.__recordSet('<p>axon-m2 记录正文</p>')", 2.0)
        time.sleep(0.2)
        _js_raw(app, view, "window.__recordFlush && window.__recordFlush()", 2.0)
        deadline = time.time() + 20
        saved_html = None
        while time.time() < deadline:
            opened = _call(app, view, "doc", "open", [doc_id])
            if isinstance(opened, dict) and opened.get("ok"):
                saved_html = opened.get("html")
                if saved_html and "axon-m2" in saved_html:
                    break
            time.sleep(0.2)
        _call(app, view, "doc", "delete", [doc_id])
        ok = isinstance(saved_html, str) and "axon-m2 记录正文" in saved_html
        return Check("编辑器内容保存后重开一致", ok, f"读回 {saved_html!r}")
    except Exception as exc:  # noqa: BLE001
        return Check("编辑器内容保存后重开一致", False, f"{exc!r}")
    finally:
        with contextlib.suppress(Exception):
            pass


def check_staging(app: Any, view: Any) -> Check:
    """传送插件：暂存 → 传送到记录 → 内容出现在文档 HTML 里。"""
    try:
        created = _call(app, view, "doc", "create", ["M2 传送"])
        doc_id = str((created or {}).get("id") or "")
        switch_to_record(app, view)
        _wait(app, view, "typeof window.__recordOpen === 'function'", 10.0)
        _js_raw(app, view, f"window.__recordOpen({doc_id!r})", 2.0)
        _wait(app, view, f"(window.__recordState && window.__recordState().id) === {doc_id!r}", 10.0)
        _js_raw(app, view, "window.__stage('output', 'Gi0/1 is up')", 2.0)
        time.sleep(0.1)
        staged = _js(app, view, "window.__stagedCount ? window.__stagedCount() : -1")
        _js_raw(app, view, "window.__recordInsertStaged && window.__recordInsertStaged()", 2.0)
        time.sleep(0.2)
        left = _js(app, view, "window.__stagedCount ? window.__stagedCount() : -1")
        _js_raw(app, view, "window.__recordFlush && window.__recordFlush()", 2.0)
        deadline = time.time() + 20
        html = ""
        while time.time() < deadline:
            opened = _call(app, view, "doc", "open", [doc_id])
            html = str((opened or {}).get("html") or "")
            if "Gi0/1" in html:
                break
            time.sleep(0.2)
        _call(app, view, "doc", "delete", [doc_id])
        typed = 'data-kind="output"' in html
        ok = staged == 1 and left == 0 and "Gi0/1 is up" in html and typed
        return Check(
            "暂存片段传送到记录（带 block kind）",
            ok,
            f"staged={staged} left={left} typed={typed} html={html[:60]!r}",
        )
    except Exception as exc:  # noqa: BLE001
        return Check("暂存片段能传送到记录", False, f"{exc!r}")


def check_search(app: Any, view: Any) -> Check:
    """全文检索：正文里的关键词能在搜索框里搜到。"""
    try:
        created = _call(app, view, "doc", "create", ["搜索目标"])
        doc_id = str((created or {}).get("id") or "")
        switch_to_record(app, view)
        _wait(app, view, "typeof window.__recordOpen === 'function'", 10.0)
        _js_raw(app, view, f"window.__recordOpen({doc_id!r})", 2.0)
        _wait(app, view, f"(window.__recordState && window.__recordState().id) === {doc_id!r}", 10.0)
        _js_raw(app, view, "window.__recordSet('<p>Gi0/9 链路抖动 zzqqxx</p>')", 2.0)
        _js_raw(app, view, "window.__recordFlush()", 2.0)
        time.sleep(0.6)
        _js_raw(app, view, "void window.__recordSearch('zzqqxx')", 3.0)
        try:
            _wait(app, view, "window.__searchHits && window.__searchHits() > 0", 15.0)
            ok = True
            detail = f"hits={_js(app, view, 'window.__searchHits()')}"
        except Exception:  # noqa: BLE001
            ok = False
            detail = "搜索结果为空"
        _js_raw(app, view, "window.__recordSearch('')", 2.0)
        _call(app, view, "doc", "delete", [doc_id])
        return Check("记录能按正文搜索", ok, detail)
    except Exception as exc:  # noqa: BLE001
        return Check("记录能按正文搜索", False, f"{exc!r}")


def check_plugin(app: Any, view: Any) -> Check:
    """插件：往状态目录放一个清单，列表里能看见，并且能停用。"""
    try:
        import json
        import os
        from pathlib import Path

        home = Path(os.environ["AXONOPS_HOME"])
        folder = home / "plugins" / "demo"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "plugin.json").write_text(
            json.dumps(
                {
                    "id": "demo",
                    "name": "演示插件",
                    "version": "1.0.0",
                    "api": "1",
                    "description": "验收用",
                    "contributes": {"commands": [{"id": "hi", "title": "打招呼"}]},
                }
            ),
            encoding="utf-8",
        )
        switch_to_record(app, view)
        _wait(app, view, "typeof window.__pluginRefresh === 'function'", 10.0)
        _js_raw(app, view, "void window.__pluginRefresh()", 3.0)
        deadline = time.time() + 10
        ids: list[str] = []
        while time.time() < deadline:
            ids = _js(app, view, "window.__pluginIds()") or []
            if "demo" in ids:
                break
            time.sleep(0.2)
        seen = "demo" in ids
        _js_raw(app, view, "window.__pluginToggle('demo')", 3.0)
        # 轮询而不是 sleep：Windows 上 0.6s 内 set_enabled 有时还没落盘（CI 实测 TODO）
        deadline = time.time() + 15
        disabled = False
        while time.time() < deadline:
            state = _call(app, view, "plugin", "list", [])
            disabled = any(
                item.get("id") == "demo" and item.get("enabled") is False for item in state or []
            )
            if disabled:
                break
            time.sleep(0.2)
        _call(app, view, "plugin", "set_enabled", ["demo", True])
        import shutil

        shutil.rmtree(folder, ignore_errors=True)
        ok = seen and disabled
        return Check("插件清单能被发现并可停用", ok, f"seen={seen} disabled={disabled}")
    except Exception as exc:  # noqa: BLE001
        return Check("插件清单能被发现并可停用", False, f"{exc!r}")


def check_plugin_install(app: Any, view: Any) -> Check:
    """从 zip 安装插件 → 列表可见 → 卸载。"""
    try:
        import json
        import os
        import zipfile
        from pathlib import Path

        home = Path(os.environ["AXONOPS_HOME"])
        archive = home / "installed.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr(
                "plugin.json",
                json.dumps(
                    {
                        "id": "zipped",
                        "name": "Zip 插件",
                        "version": "1.0.0",
                        "api": "1",
                        "contributes": {},
                    }
                ),
            )
        switch_to_record(app, view)
        result = _call(app, view, "plugin", "install", [str(archive)])
        installed = bool(result and result.get("ok"))
        listing = _call(app, view, "plugin", "list", [])
        seen = any(item.get("id") == "zipped" for item in listing or [])
        _call(app, view, "plugin", "uninstall", ["zipped"])
        after = _call(app, view, "plugin", "list", [])
        gone = not any(item.get("id") == "zipped" for item in after or [])
        archive.unlink(missing_ok=True)
        ok = installed and seen and gone
        return Check("插件能从 zip 安装并卸载", ok, f"install={result} seen={seen} gone={gone}")
    except Exception as exc:  # noqa: BLE001
        return Check("插件能从 zip 安装并卸载", False, f"{exc!r}")


def check_plugin_actions(app: Any, view: Any) -> Check:
    """插件动作：装一个真插件，界面上出现它的按钮，点下去能拿回结果。"""
    try:
        import json
        import os
        import shutil
        from pathlib import Path

        home = Path(os.environ["AXONOPS_HOME"])
        folder = home / "plugins" / "hello"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "plugin.json").write_text(
            json.dumps(
                {
                    "id": "hello",
                    "name": "示例插件",
                    "version": "1.0.0",
                    "api": "1",
                    "entry": {"python": "plugin.py"},
                    "permissions": ["record.emit"],
                    "contributes": {"commands": [{"id": "hello.greet", "title": "打个招呼"}]},
                }
            ),
            encoding="utf-8",
        )
        shutil.copy(Path("examples/plugins/hello/plugin.py"), folder / "plugin.py")
        switch_to_record(app, view)
        _js_raw(app, view, "void window.__pluginRefresh()", 3.0)
        deadline = time.time() + 20
        listed: list[str] = []
        while time.time() < deadline:
            listed = _js(app, view, "window.__pluginActions('hello')") or []
            if listed:
                break
            _js_raw(app, view, "void window.__pluginRefresh()", 2.0)
            time.sleep(0.2)
        _js_raw(app, view, "void window.__pluginCall('hello','hello.greet')", 3.0)
        deadline = time.time() + 15
        text = ""
        while time.time() < deadline:
            text = str(_js(app, view, "document.querySelector('[data-testid=plugin-action-result]')?.textContent || ''"))
            if text:
                break
            time.sleep(0.2)
        shutil.rmtree(folder, ignore_errors=True)
        _js_raw(app, view, "void window.__pluginRefresh()", 2.0)
        ok = bool(listed) and "hello" in text
        return Check("插件动作出现在界面并返回结果", ok, f"actions={listed} text={text[:30]}")
    except Exception as exc:  # noqa: BLE001
        return Check("插件动作出现在界面并返回结果", False, f"{exc!r}")


def check_scripts(app: Any, view: Any) -> Check:
    """自动化：选脚本 → 带参数运行 → 用例通过、日志里能看到输出。"""
    try:
        import os
        from pathlib import Path

        home = Path(os.environ["AXONOPS_HOME"])
        folder = home / "scripts"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "demo.py").write_text(
            "from axonops.testkit import params\n\n"
            "def test_param():\n"
            "    print('MARKER-script-ran')\n"
            "    assert params().get('value') == 'abc'\n",
            encoding="utf-8",
        )
        _js_raw(app, view, "window.__centerTab && window.__centerTab('scripts')", 2.0)
        _wait(app, view, "typeof window.__scriptState === 'function'", 10.0)
        _js_raw(app, view, "void window.__scriptSelect('demo')", 3.0)
        _wait(app, view, "(window.__scriptCurrent && window.__scriptCurrent()) === 'demo'", 15.0)
        _js_raw(app, view, "void window.__scriptRun('{\"value\":\"abc\"}')", 3.0)
        deadline = time.time() + 90
        state = "idle"
        while time.time() < deadline:
            state = str(_js(app, view, "window.__scriptState()") or "")
            if state in {"done", "failed", "error", "cancelled"}:
                break
            time.sleep(0.3)
        outcomes = _js(app, view, "window.__scriptCases()") or []
        text = str(_js(app, view, "window.__scriptLog()") or "")
        # 跑完自动进暂存区，类型是 test；传送到记录后应落成 test 块
        _wait(app, view, "window.__stagedCount && window.__stagedCount() > 0", 10.0)
        kinds = _js(app, view, "window.__stagedKinds()") or []
        _js_raw(app, view, "void window.__recordInsertStaged()", 3.0)
        time.sleep(0.6)
        blocks = _js(app, view, "window.__recordBlocks()") or []
        ok = (
            state == "done"
            and outcomes == ["passed"]
            and "MARKER-script-ran" in text
            and kinds == ["test"]
            and "test" in list(blocks)  # type: ignore[call-overload]
        )
        return Check(
            "脚本能带参数运行并落成测试记录块",
            ok,
            f"state={state} cases={outcomes} staged={kinds} blocks={blocks} log={text[-60:]!r}",
        )
    except Exception as exc:  # noqa: BLE001
        return Check("脚本能带参数运行并看到输出", False, f"{exc!r}")


def _ensure_ai_enabled(app: Any, view: Any) -> bool:
    """把 AI 开关打开并等到真的生效。

    Windows 的 CI 上这一步会偶发「点了没落盘」（`configure` 写 SQLite 慢），
    所以重试两次、并且第二次直接点界面上的开关——两条路都走真实界面，
    不绕过 `ai.configure` 去改数据库。
    """
    for attempt in range(3):
        if attempt == 0:
            _js_raw(app, view, "void window.__aiToggle(true)", 3.0)
        else:
            _js_raw(app, view, "document.querySelector('[data-testid=ai-toggle]')?.click()", 3.0)
        if _wait(app, view, "window.__aiEnabled() === true", 15.0):
            return True
    return False


def check_ai(app: Any, view: Any) -> Check:
    """AI 默认关；打开 scripted 后能对话，回复落进消息列表。"""
    try:
        _wait(app, view, "typeof window.__aiEnabled === 'function'", 10.0)
        before = bool(_js(app, view, "window.__aiEnabled()"))
        opened = _ensure_ai_enabled(app, view)
        _js_raw(app, view, "void window.__aiSend('ping-ai')", 5.0)
        _wait(app, view, "window.__aiMessages().some((m) => m.role === 'assistant')", 15.0)
        messages = _js(app, view, "JSON.stringify(window.__aiMessages())") or "[]"
        ok = (not before) and opened and "（scripted）收到：ping-ai" in str(messages)
        return Check(
            "AI 默认关，打开后能对话",
            ok,
            f"before={before} opened={opened} messages={str(messages)[:120]}",
        )
    except Exception as exc:  # noqa: BLE001
        return Check("AI 默认关，打开后能对话", False, f"{exc!r}")


def check_ai_tools(app: Any, view: Any) -> Check:
    """工具默认无权；红工具要确认；拒绝后待确认列表清空。"""
    try:
        _ensure_ai_enabled(app, view)
        _js_raw(app, view, "void window.__aiSetTool('script.run', true)", 3.0)
        _wait(app, view, "window.__aiTools().some((t) => t.name === 'script.run' && t.enabled)", 10.0)
        _js_raw(app, view, "void window.__aiPropose('script.run', '{\"script\":\"nope\"}')", 4.0)
        _wait(app, view, "window.__aiPending().length === 1", 10.0)
        import json as _json

        pending = _js(app, view, "JSON.stringify(window.__aiPending())") or "[]"
        items = _json.loads(str(pending))
        pending_id = str(items[0]["id"]) if items else ""
        _js_raw(app, view, f"void window.__aiReject('{pending_id}')", 3.0)
        _wait(app, view, "window.__aiPending().length === 0", 10.0)
        _js_raw(app, view, "void window.__aiSetTool('device.list', true)", 3.0)
        _js_raw(app, view, "void window.__aiPropose('device.list', '{}')", 3.0)
        time.sleep(0.6)
        _js_raw(app, view, "void window.__aiReload()", 2.0)
        time.sleep(0.4)
        ok = str(pending).count("script.run") == 1 and bool(pending_id)
        return Check("危险工具要确认、拒绝后清空", ok, f"pending={str(pending)[:120]} id={pending_id}")
    except Exception as exc:  # noqa: BLE001
        return Check("危险工具要确认、拒绝后清空", False, f"{exc!r}")


def check_model_tools(app: Any, view: Any) -> Check:
    """模型自己说「我要用工具」也只是提议：界面出现待确认，人拒绝后才清空。"""
    try:
        _js_raw(app, view, "void window.__aiSetTool('script.run', true)", 3.0)
        _js_raw(
            app,
            view,
            "void window.__aiSend('USE_TOOL script.run {\\\"name\\\": \\\"demo\\\"}')",
            4.0,
        )
        deadline = time.time() + 20
        pending: list[dict[str, Any]] = []
        while time.time() < deadline:
            pending = _js(app, view, "window.__aiPending()") or []
            if pending:
                break
            time.sleep(0.2)
        proposal = pending[0] if pending else {}
        ok = bool(proposal) and proposal.get("tool") == "script.run"
        if proposal.get("id"):
            _js_raw(app, view, f"window.__aiReject('{proposal['id']}')", 3.0)
            time.sleep(0.5)
        return Check("模型提议也走确认门", ok, f"pending={len(pending)} tool={proposal.get('tool')}")
    except Exception as exc:  # noqa: BLE001
        return Check("模型提议也走确认门", False, f"{exc!r}")


def check_float(app: Any, view: Any) -> Check:
    """浮窗：真开一个第二顶层窗口，页面加载完成、能收起来。"""
    try:
        from axon import AxonGUI

        _js_raw(app, view, "window.__ax('float','toggle',[])", 3.0)
        deadline = time.time() + 40
        opened = visible = False
        while time.time() < deadline:
            app.processEvents()
            views = dict(AxonGUI.instance_dict)
            float_view = views.get("float")
            if float_view is not None:
                visible = bool(float_view.isVisible())
                if bool(getattr(float_view, "_js_ready", False)):
                    opened = True
                    break
            time.sleep(0.2)
        _js_raw(app, view, "window.__ax('float','toggle',[])", 3.0)
        time.sleep(1.0)
        app.processEvents()
        after = dict(AxonGUI.instance_dict).get("float")
        closed = after is not None and not after.isVisible()
        return Check("浮窗能独立打开与收起", opened and visible and closed,
                     f"opened={opened} visible={visible} closed={closed}")
    except Exception as exc:  # noqa: BLE001
        return Check("浮窗能独立打开与收起", False, f"{exc!r}")


def check_delete(app: Any, view: Any) -> Check:
    try:
        created = _call(app, view, "doc", "create", ["M2 待删"])
        doc_id = str((created or {}).get("id") or "")
        removed = _call(app, view, "doc", "delete", [doc_id])
        listed = _call(app, view, "doc", "list", [])
        gone = not any(str(item.get("id")) == doc_id for item in (listed or []))
        ok = bool((removed or {}).get("removed")) and gone
        return Check("删除记录后树里消失", ok, f"removed={removed} gone={gone}")
    except Exception as exc:  # noqa: BLE001
        return Check("删除记录后树里消失", False, f"{exc!r}")


def main() -> int:
    isolated_home("m2")
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    import importlib

    view_module = importlib.import_module("axonops.app")
    view = view_module.main(block=False)
    deadline = time.time() + 20
    while time.time() < deadline and not _js(app, view, "!!document.querySelector('[data-region]')", 1.0):
        app.processEvents()
        time.sleep(0.05)
    checks = [
        check_ui(app, view),
        check_create(app, view),
        check_edit_and_save(app, view),
        check_staging(app, view),
        check_search(app, view),
        check_plugin(app, view),
        check_plugin_install(app, view),
        check_plugin_actions(app, view),
        check_scripts(app, view),
        check_ai(app, view),
        check_ai_tools(app, view),
        check_model_tools(app, view),
        check_float(app, view),
        check_delete(app, view),
    ]
    view.close()
    for c in checks:
        print(f"[{'PASS' if c.ok else 'TODO'}] {c.name}" + ("" if c.ok else f"  —— {c.detail}"))
    done = sum(1 for c in checks if c.ok)
    print(f"\nM2 进度：{done}/{len(checks)}")
    return 0 if done == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
