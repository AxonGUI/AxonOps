"""插件面板的后端入口。"""

from __future__ import annotations

import builtins
from typing import Any

from axon import AxonController

from .registry import registry


@AxonController("*", id="plugin")
class PluginController:
    def list(self) -> builtins.list[dict[str, Any]]:
        return [
            {
                "id": view.id,
                "name": view.name,
                "version": view.version,
                "description": view.description,
                "enabled": view.enabled,
                "error": view.error,
                "contributes": view.contributes,
                "permissions": list(view.permissions),
            }
            for view in registry.views()
        ]

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        return registry.set_enabled(plugin_id, enabled)

    def install(self, zip_path: str, replace: bool = False) -> dict[str, Any]:
        return registry.install_zip(zip_path, replace=replace)

    def uninstall(self, plugin_id: str) -> dict[str, Any]:
        return registry.uninstall(plugin_id)

    def web_scripts(self) -> builtins.list[dict[str, str]]:
        """已启用插件的 Web 渲染器源码（前端注入后调用 registerRichBlock）。"""
        return registry.web_scripts()

    def actions(self, plugin_id: str) -> builtins.list[str]:
        return registry.actions(plugin_id)

    def call(self, plugin_id: str, action: str, args: builtins.list[Any] | None = None) -> Any:
        try:
            return registry.call_action(plugin_id, action, args)
        except Exception as exc:  # noqa: BLE001 - 插件异常返回给界面，不冒泡
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
