"""契约模型（由 tools/gen_contracts.py 生成，不要手改）。

- `operation_event`：设备操作/传输/脚本事件（OperationEvent v1）
- `plugin`：插件清单（plugin.json）
- `errors`：错误码表（AX-*）
"""

from axonops.contracts.errors import ERRORS, FAMILIES, ErrorInfo, describe
from axonops.contracts.operation_event import Actor, Meta, OperationEvent, Session
from axonops.contracts.plugin import PluginJson as PluginManifest

__all__ = [
    "ERRORS",
    "FAMILIES",
    "Actor",
    "ErrorInfo",
    "Meta",
    "OperationEvent",
    "PluginManifest",
    "Session",
    "describe",
]
