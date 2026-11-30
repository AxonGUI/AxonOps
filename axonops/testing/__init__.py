"""pytest 自动化（M4）：脚本跑在子进程里，结果落成结构化数据。"""

from __future__ import annotations

from .runner import RunState, runner, scripts_dir

__all__ = ["RunState", "runner", "scripts_dir"]
