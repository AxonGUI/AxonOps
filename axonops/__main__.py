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
    while time.time() < deadline:
        app.processEvents()
        if bool(getattr(window, "_js_ready", False)):
            print("SMOKE PASS", flush=True)
            return 0
        time.sleep(0.1)
    print("SMOKE FAIL: 前端通道没有建立", flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
