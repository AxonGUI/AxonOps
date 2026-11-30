"""打桌面应用（PyInstaller onedir）。

为什么不用 `pyinstaller axonops/app.py`：那个模块没有 `main()`，
相对导入也需要 `--paths`；更重要的是要把 `web/dist` 作为数据文件带进去，
否则启动后前端 404、窗口一片空白。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    name = "AxonOps"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        name,
        "--paths",
        str(ROOT),
        "--collect-submodules",
        "axonops",
        "--add-data",
        f"{ROOT / 'web' / 'dist'}{os.pathsep}web/dist",
        # 图标：Windows 会把它嵌进 exe（.ico），其余平台用 png 做窗口图标
        "--icon",
        str(ROOT / "axonops" / "assets" / ("icon.ico" if os.name == "nt" else "icon.png")),
        "--add-data",
        f"{ROOT / 'axonops' / 'assets'}{os.pathsep}axonops/assets",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
        str(ROOT / "tools" / "entry.py"),
        *argv,
    ]
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
