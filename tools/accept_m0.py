"""M0 验收脚本（先写红，再实现到绿）。

用法：`.venv/bin/python tools/accept_m0.py`，退出码 0 表示 M0 完成。
现在跑必然失败——这是刻意的：它是 M0 的唯一验收标准，不是测试套件的一部分。
"""

from __future__ import annotations

import importlib
import os
import sys
from dataclasses import dataclass


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def check_package() -> Check:
    # 用 importlib 而不是静态 import：M0 之前 axonops.app 不存在，静态 import 会让 mypy 报错
    try:
        importlib.import_module("axonops")
    except ModuleNotFoundError:
        return Check("axonops 包可导入", False, "未实现：axonops/__init__.py")
    return Check("axonops 包可导入", True, "-")


def check_window() -> Check:
    try:
        module = importlib.import_module("axonops.app")
    except ModuleNotFoundError:
        return Check("主窗口可见", False, "未实现：axonops/app.py")
    try:
        view = module.main(block=False)
        handle = view.windowHandle()
        visible = bool(view.isVisible()) and bool(handle is not None and handle.isExposed())
        return Check("主窗口可见", visible, f"isVisible={view.isVisible()} isExposed={visible}")
    except Exception as exc:  # noqa: BLE001  # pragma: no cover - 未实现阶段的兜底
        return Check("主窗口可见", False, f"启动失败：{exc!r}")


def check_regions() -> Check:
    return Check("三区骨架（设备/记录/AI）", False, "未实现：前端三区 + DOM 断言")


def check_local_terminal() -> Check:
    return Check("本地终端能跑 dir/echo 并回显", False, "未实现：ConPTY/pty + xterm 通路")


def check_doc_roundtrip() -> Check:
    return Check(".mdoc 新建 → 保存 → 重开内容一致", False, "未实现：文档存储")


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    checks = [
        check_package(),
        check_window(),
        check_regions(),
        check_local_terminal(),
        check_doc_roundtrip(),
    ]
    for c in checks:
        mark = "PASS" if c.ok else "TODO"
        print(f"[{mark}] {c.name}" + ("" if c.ok else f"  —— {c.detail}"))
    done = sum(1 for c in checks if c.ok)
    print(f"\nM0 进度：{done}/{len(checks)}")
    return 0 if done == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
