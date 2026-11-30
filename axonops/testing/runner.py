"""把 `${state}/scripts/*.py` 里的 pytest 脚本跑起来。

为什么是子进程：脚本里会 `import pytest`、会意外 `sys.exit`、会卡死；放进主进程
就等于把「一个写错的脚本」变成「整个工作台崩掉」。子进程 + 超时 + 可杀，边界清楚。
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..paths import state_dir

Emit = Callable[[str, list[Any]], None]


def scripts_dir() -> Path:
    path = state_dir() / "scripts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_scripts() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in sorted(scripts_dir().glob("*.py")):
        items.append({"name": path.stem, "path": str(path), "size": path.stat().st_size})
    return items


@dataclass
class CaseResult:
    nodeid: str
    outcome: str
    duration: float = 0.0
    message: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"nodeid": self.nodeid, "outcome": self.outcome, "duration": self.duration, "message": self.message}


@dataclass
class RunState:
    run_id: str
    script: str
    params: dict[str, Any] = field(default_factory=dict)
    state: str = "queued"  # queued | running | done | failed | cancelled | error
    lines: list[str] = field(default_factory=list)
    cases: list[CaseResult] = field(default_factory=list)
    timeout: float = 600.0
    cancel_requested: bool = False
    exit_code: int | None = None
    error: str = ""
    started: float = field(default_factory=time.time)
    ended: float | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "script": self.script,
            "params": self.params,
            "state": self.state,
            "lines": self.lines[-400:],
            "cases": [case.to_json() for case in self.cases],
            "exit_code": self.exit_code,
            "error": self.error,
            "started": self.started,
            "ended": self.ended,
        }


class ScriptRunner:
    def __init__(self) -> None:
        self._runs: dict[str, RunState] = {}
        self._history: list[dict[str, Any]] = _load_history()
        self._procs: dict[str, subprocess.Popen[str]] = {}
        self._lock = threading.Lock()
        self._queue: list[RunState] = []
        self._wake = threading.Condition(self._lock)
        self._worker: threading.Thread | None = None
        self._emit: Emit | None = None

    def set_emitter(self, emit: Emit | None) -> None:
        self._emit = emit

    def _event(self, name: str, payload: list[Any]) -> None:
        if self._emit is not None:
            with contextlib.suppress(Exception):  # 事件发不出去不该影响跑脚本
                self._emit(name, payload)

    def run(self, script: str, params: dict[str, Any] | None = None, timeout: float = 600.0) -> dict[str, Any]:
        path = scripts_dir() / f"{script}.py"
        if not path.is_file():
            return {"ok": False, "error": f"没有这个脚本：{script}"}
        run = RunState(
            run_id=uuid.uuid4().hex[:8], script=script, params=dict(params or {}), timeout=timeout
        )
        with self._lock:
            run.state = "queued"
            self._runs[run.run_id] = run
            self._queue.append(run)
            # 位次要算上「正在跑的那一条」：用户看到的是「前面还有几个人」
            position = sum(1 for item in self._runs.values() if item.state in ("running", "queued"))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._drain, name="axonops-runs", daemon=True)
                self._worker.start()
            self._wake.notify()
        self._event("test:queued", [{"run_id": run.run_id, "script": script, "position": position}])
        return {"ok": True, "run_id": run.run_id, "position": position}

    def _drain(self) -> None:
        """串行跑队列：同一时刻只允许一个脚本占着设备，避免两条用例互相踩。"""
        while True:
            with self._lock:
                while not self._queue:
                    self._wake.wait(timeout=1.0)
                    if not self._queue:
                        return
                run = self._queue.pop(0)
                if run.state == "cancelled":
                    continue
                run.state = "running"
            self._event("test:started", [{"run_id": run.run_id, "script": run.script}])
            self._execute(run, scripts_dir() / f"{run.script}.py", run.timeout)

    def _execute(self, run: RunState, path: Path, timeout: float) -> None:
        report = scripts_dir() / f".report-{run.run_id}.json"
        env = os.environ.copy()
        env["AXONOPS_PARAMS"] = json.dumps(run.params, ensure_ascii=False)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        command = [
            sys.executable,
            "-m",
            "pytest",
            str(path),
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--capture=tee-sys",  # 脚本里的 print 也进日志，不然用户只看到 pytest 的进度
            "--json-report",
            f"--json-report-file={report}",
        ]
        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                cwd=str(path.parent),
            )
        except OSError as exc:
            run.state = "error"
            run.error = f"起不来：{exc}"
            run.ended = time.time()
            self._record(run)
            self._event("test:done", [run.run_id, run.state])
            return
        with self._lock:
            self._procs[run.run_id] = proc

        def pump() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.rstrip("\r\n")
                run.lines.append(line)
                self._event("test:output", [run.run_id, line])

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            proc.wait(timeout=timeout)
            run.exit_code = proc.returncode
            if run.cancel_requested:
                # 取消是「用户让它停」，不该记成失败：否则运行中心里看到的是
                # 一屏红色 FAILED，分不清是脚本错还是人按了取消。
                run.state = "cancelled"
                run.error = "已取消"
            else:
                run.state = "done" if proc.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            self._kill(proc)
            run.state = "cancelled"
            run.error = f"超过 {timeout:.0f} 秒没结束，已终止"
        finally:
            reader.join(timeout=5)
            with self._lock:
                self._procs.pop(run.run_id, None)
            self._load_cases(run, report)
            run.ended = time.time()
            self._record(run)
            self._event("test:done", [run.run_id, run.state])

    def _load_cases(self, run: RunState, report: Path) -> None:
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        finally:
            report.unlink(missing_ok=True)
        for test in data.get("tests", []):
            outcome = str(test.get("outcome") or "")
            message = ""
            call = test.get("call") or {}
            if call.get("longrepr"):
                message = str(call["longrepr"]).strip()[:2000]
            run.cases.append(
                CaseResult(
                    nodeid=str(test.get("nodeid") or ""),
                    outcome=outcome,
                    duration=float(test.get("duration") or 0.0),
                    message=message,
                )
            )

    @staticmethod
    def _kill(proc: subprocess.Popen[str]) -> None:
        if proc.poll() is not None:
            return
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
            )
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    def _record(self, run: RunState) -> None:
        """把一次运行的摘要写进历史（内存 + 磁盘），供「运行中心」查看。

        只存摘要不存全文：日志可能几十 MB，历史要看的是「哪次、结果、多久、
        哪个脚本」，正文留在记录页里。磁盘文件保留最近 200 条。
        """
        summary = {
            "run_id": run.run_id,
            "script": run.script,
            "params": run.params,
            "state": run.state,
            "exit_code": run.exit_code,
            "error": run.error,
            "started": run.started,
            "ended": run.ended,
            "duration": round((run.ended or time.time()) - run.started, 2),
            "passed": sum(1 for case in run.cases if case.outcome == "passed"),
            "failed": sum(1 for case in run.cases if case.outcome == "failed"),
        }
        with self._lock:
            self._history = [item for item in self._history if item.get("run_id") != run.run_id]
            self._history.append(summary)
            self._history = self._history[-200:]
            _save_history(self._history)

    def history(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)
            active = [
                {
                    "run_id": run.run_id,
                    "script": run.script,
                    "params": run.params,
                    "state": run.state,
                    "exit_code": None,
                    "error": run.error,
                    "started": run.started,
                    "ended": None,
                    "duration": round(time.time() - run.started, 2),
                    "passed": 0,
                    "failed": 0,
                }
                for run in self._runs.values()
                if run.state in ("queued", "running")
            ]
        known = {item["run_id"] for item in active}
        merged = active + [item for item in reversed(items) if item["run_id"] not in known]
        return merged[: max(1, int(limit))]

    def queue(self) -> list[dict[str, Any]]:
        """排队视图：界面不需要知道内部线程，只要「谁在跑、谁在等」。"""
        with self._lock:
            items = [
                {"run_id": run.run_id, "script": run.script, "state": "queued", "position": index + 1}
                for index, run in enumerate(self._queue)
            ]
            running = [
                {"run_id": run.run_id, "script": run.script, "state": "running"}
                for run in self._runs.values()
                if run.state == "running"
            ]
        return running + items

    def status(self, run_id: str) -> dict[str, Any]:
        run = self._runs.get(run_id)
        if run is None:
            return {"ok": False, "error": f"没有这次运行：{run_id}"}
        return {"ok": True, **run.to_json()}

    def cancel(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            proc = self._procs.get(run_id)
            queued = next((item for item in self._queue if item.run_id == run_id), None)
            if queued is not None:
                # 还在排队：直接从队列摘掉，不用等它开跑
                self._queue.remove(queued)
                queued.state = "cancelled"
                queued.error = "已取消"
                queued.ended = time.time()
                self._record(queued)
                return {"ok": True}
        if proc is None:
            return {"ok": False, "error": "这次运行已经结束"}
        run = self._runs.get(run_id)
        if run is not None:
            run.cancel_requested = True
        self._kill(proc)
        return {"ok": True}


HISTORY_FILE = "runs.json"


def _history_path() -> Path:
    path = state_dir() / HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load_history() -> list[dict[str, Any]]:
    try:
        data = json.loads(_history_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def _save_history(items: list[dict[str, Any]]) -> None:
    """原子写：先写临时文件再替换，避免中断留下半个 JSON。"""
    path = _history_path()
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


# 单例放在文件末尾：它构造时要读历史文件，而读取函数定义在下面
# （提前构造会 NameError，mypy 不会报这种「模块级执行顺序」问题）。
runner = ScriptRunner()
