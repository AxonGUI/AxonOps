"""自动化面板的后端入口：脚本读写、运行、轮询、取消。"""

from __future__ import annotations

import json
from typing import Any

from axon import AxonController, AxonEvent

from .runner import runner, scripts_dir


def _web_name() -> str:
    from ..terminal.runtime import web_name

    return web_name()


def _emit(event: str, payload: list[Any]) -> None:
    AxonEvent.dispatch_js_event(_web_name(), event, payload)


runner.set_emitter(_emit)


@AxonController("*", id="testing")
class TestingController:
    def list_scripts(self) -> list[dict[str, Any]]:
        return [
            {"name": path.stem, "size": path.stat().st_size}
            for path in sorted(scripts_dir().glob("*.py"))
        ]

    def read_script(self, name: str) -> dict[str, Any]:
        path = scripts_dir() / f"{name}.py"
        if not path.is_file():
            return {"ok": False, "error": f"没有这个脚本：{name}"}
        return {"ok": True, "code": path.read_text(encoding="utf-8")}

    def write_script(self, name: str, code: str) -> dict[str, Any]:
        if not name.isidentifier():
            return {"ok": False, "error": "脚本名只能是字母、数字、下划线"}
        path = scripts_dir() / f"{name}.py"
        path.write_text(code, encoding="utf-8")
        return {"ok": True, "name": name}

    def run(self, name: str, params_json: str = "{}", timeout: float = 600.0) -> dict[str, Any]:
        try:
            params = json.loads(params_json or "{}")
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"参数不是合法 JSON：{exc.msg}"}
        if not isinstance(params, dict):
            return {"ok": False, "error": "参数必须是 JSON 对象"}
        return runner.run(name, params, timeout=timeout)

    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        """运行中心：正在跑/排队的 + 历史摘要（最近 200 条，落盘）。"""
        return runner.history(limit)

    def queue(self) -> list[dict[str, Any]]:
        return runner.queue()

    def status(self, run_id: str) -> dict[str, Any]:
        return runner.status(run_id)

    def cancel(self, run_id: str) -> dict[str, Any]:
        return runner.cancel(run_id)
