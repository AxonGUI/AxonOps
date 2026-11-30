"""脚本跑在子进程里：参数能传进去、结果结构化、失败与超时能看见。"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import pytest

os.environ.setdefault("AXONOPS_HOME", tempfile.mkdtemp(prefix="axonops-runner-"))

from axonops.testing.runner import ScriptRunner, scripts_dir


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    return tmp_path


def _wait(runner: ScriptRunner, run_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = runner.status(run_id)
        if status["state"] not in ("running", "queued"):
            return status
        time.sleep(0.2)
    raise AssertionError(f"脚本超时没结束：{runner.status(run_id)}")


def test_params_reach_the_script(home: Path) -> None:
    (scripts_dir() / "echo.py").write_text(
        "from axonops.testkit import params\n\n"
        "def test_value():\n"
        "    assert params()['value'] == 42\n",
        encoding="utf-8",
    )
    runner = ScriptRunner()
    started = runner.run("echo", {"value": 42})
    assert started["ok"] is True
    status = _wait(runner, started["run_id"])
    assert status["state"] == "done"
    assert status["exit_code"] == 0
    assert [case["outcome"] for case in status["cases"]] == ["passed"]


def test_failure_is_reported_per_case(home: Path) -> None:
    (scripts_dir() / "bad.py").write_text(
        "def test_ok():\n    assert True\n\ndef test_bad():\n    assert False, 'boom'\n",
        encoding="utf-8",
    )
    runner = ScriptRunner()
    status = _wait(runner, runner.run("bad")["run_id"])
    assert status["state"] == "failed"
    assert [case["outcome"] for case in status["cases"]] == ["passed", "failed"]
    assert "boom" in status["cases"][1]["message"]


def test_timeout_cancels_the_process(home: Path) -> None:
    (scripts_dir() / "slow.py").write_text(
        "import time\n\ndef test_slow():\n    time.sleep(30)\n", encoding="utf-8"
    )
    runner = ScriptRunner()
    status = _wait(runner, runner.run("slow", timeout=3)["run_id"], timeout=60)
    assert status["state"] == "cancelled"
    assert "超过 3 秒" in status["error"]


def test_unknown_script_is_rejected(home: Path) -> None:
    assert ScriptRunner().run("nope")["ok"] is False
