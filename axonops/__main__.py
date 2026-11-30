"""AxonOps 入口：`python -m axonops`，打包后也是同一个 main()。

`--smoke` 是给 CI 用的自检：起真窗口、等前端把通道建起来、打印结果后退出。
它必须走和用户完全一样的代码路径——另写一个「测试专用」启动函数，
就测不到打包后的真实行为（漏文件、路径错位这类问题只在真启动时暴露）。
"""

from __future__ import annotations

import argparse
import sys
import time


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="axonops")
    parser.add_argument("--smoke", action="store_true", help="起窗口自检后退出（CI 用）")
    parser.add_argument("--smoke-timeout", type=float, default=60.0)
    args = parser.parse_args(argv)

    from PySide6.QtWidgets import QApplication

    from .app import create_app

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = create_app(show=True)
    if not args.smoke:
        return int(app.exec())

    deadline = time.time() + args.smoke_timeout
    ready = False
    while time.time() < deadline:
        app.processEvents()
        if bool(getattr(window, "_js_ready", False)):
            ready = True
            break
        time.sleep(0.1)
    _smoke_report("SMOKE PASS" if ready else "SMOKE FAIL: 前端通道没有建立")
    return 0 if ready else 1


def _smoke_report(message: str) -> None:
    """打包成 windowed exe 后没有 stdout，结论要落到文件里给 CI 读。"""
    import os
    from pathlib import Path

    from .paths import state_dir

    print(message, flush=True) if sys.stdout is not None else None
    target = Path(os.environ.get("AXONOPS_SMOKE_LOG") or state_dir() / "smoke.log")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(message + "\n", encoding="utf-8")
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
