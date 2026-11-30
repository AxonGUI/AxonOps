"""首次启动的说明框：数据在哪、插件怎么装、为什么系统会拦。

只做一次（`<state>/welcomed` 标记），之后不再打扰；`AXONOPS_SKIP_WELCOME=1`
可以跳过一次（CI 与验收用，不写标记）。
"""

from __future__ import annotations

import os
from pathlib import Path

from . import paths

TITLE = "欢迎使用 AxonOps"


def marker_path() -> Path:
    return paths.state_dir() / "welcomed"


def needs_welcome() -> bool:
    """还没看过、也没被要求跳过，才需要弹。"""
    if os.environ.get("AXONOPS_SKIP_WELCOME") == "1":
        return False
    return not marker_path().is_file()


def mark_welcomed() -> None:
    marker = marker_path()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1", encoding="utf-8")


def summary() -> str:
    """说明文字：内容都是真实路径，用户能照着去找。"""
    state = paths.state_dir()
    return (
        "数据都存在这一台机器上：\n"
        f"  记录与配置  {state}\n"
        f"  插件目录    {state / 'plugins'}\n"
        f"  运行历史    {state / 'runs.json'}\n\n"
        "几件要知道的事：\n"
        "  · 安装包没有代码签名，Windows 会提示「已保护你的电脑」——点「更多信息 → 仍要运行」。\n"
        "  · 会话与传输默认不做任何转发，唯一对外开放的是本机回环的静态服务。\n"
        "  · 插件只能通过 plugin.json 声明的能力工作，装之前先看一眼它要哪些权限。\n"
        "  · 记录里点「保存」或按 Ctrl+Shift+S 才算留痕；关窗口前会自动存一次。\n"
    )


def show(view: object) -> None:  # pragma: no cover - 需要真实窗口
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

    dialog = QDialog(view)  # type: ignore[arg-type]
    dialog.setWindowTitle(TITLE)
    dialog.setMinimumWidth(520)
    layout = QVBoxLayout(dialog)
    heading = QLabel(TITLE)
    heading.setStyleSheet("font-size: 16px; font-weight: 600;")
    body = QLabel(summary())
    body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    body.setWordWrap(True)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("知道了")
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(heading)
    layout.addWidget(body)
    layout.addWidget(buttons)
    # 非阻塞：说明框开着的时候主窗口照常可用，关掉才写标记。
    # 用 exec() 会卡住启动流程——验收脚本和「打开就能用」都会被它拖住。
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    dialog.finished.connect(lambda _result: mark_welcomed())
    dialog.open()


def maybe_show(view: object) -> None:  # pragma: no cover - 需要真实窗口
    if needs_welcome():
        show(view)
