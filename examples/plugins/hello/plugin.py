"""示例插件：注册一个动作，界面点一下就能拿到结果。

它演示的是最小契约：`activate(host)` 里只能通过 host 注册动作，
动作 id 必须以插件 id 开头（`hello.`），这样界面上的按钮能按插件归组。
"""

from __future__ import annotations

from typing import Any


def activate(host: Any) -> None:
    host.require("record.emit")

    def greet(*_args: Any) -> str:
        return "你好，来自 hello 插件。"

    host.register_action("hello.greet", greet)
