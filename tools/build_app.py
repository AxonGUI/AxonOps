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
        # 图标：Windows 嵌 .ico；macOS 只认 .icns（release 工作流里用 sips+iconutil 生成）；
        # Linux 不嵌图标（窗口图标由 app.py 的 setWindowIcon 负责），给了 PNG 反而会告警。
        *(
            ["--icon", str(ROOT / "axonops" / "assets" / "icon.ico")]
            if os.name == "nt"
            else ["--icon", str(ROOT / "build" / "icon.icns")]
            if sys.platform == "darwin" and (ROOT / "build" / "icon.icns").is_file()
            else []
        ),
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
