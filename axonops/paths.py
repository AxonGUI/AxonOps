"""应用数据目录：测试可用 AXONOPS_HOME 指到临时目录。"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def state_dir() -> Path:
    override = os.environ.get("AXONOPS_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "AxonOps"
    return Path.home() / ".local" / "share" / "AxonOps"


def db_path() -> Path:
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "axonops.db"
