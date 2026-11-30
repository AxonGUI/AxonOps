"""插件系统（M3）：清单驱动，主程序只认 `contributes`，不认插件内部实现。"""

from __future__ import annotations

from .registry import PluginRegistry, PluginView, registry

__all__ = ["PluginRegistry", "PluginView", "registry"]
