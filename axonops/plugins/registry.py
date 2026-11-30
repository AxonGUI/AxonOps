"""插件发现、启停与最小宿主 API。

目录约定：`<state>/plugins/<插件目录>/plugin.json`。启用状态存 `<state>/plugins.json`，
这样「装了但关着」不会在重启后变成开着。
"""

from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..paths import state_dir
from .manifest import ManifestError, PluginManifest, load_manifest

DEFAULT_ENABLED = True


@dataclass
class PluginView:
    id: str
    name: str
    version: str
    description: str
    enabled: bool
    error: str = ""
    contributes: dict[str, Any] = field(default_factory=dict)
    permissions: list[str] = field(default_factory=list)


def plugins_dir() -> Path:
    path = state_dir() / "plugins"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _state_path() -> Path:
    return state_dir() / "plugins.json"


def _load_state() -> dict[str, bool]:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {str(key): bool(value) for key, value in data.items()} if isinstance(data, dict) else {}


def _save_state(state: dict[str, bool]) -> None:
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


class PluginHost:
    """传给插件 `activate(host)` 的宿主：只给注册能力，不给 GUI 句柄。"""

    def __init__(self, manifest: PluginManifest) -> None:
        self.manifest = manifest
        self.actions: dict[str, Callable[..., Any]] = {}

    def register_action(self, action_id: str, handler: Callable[..., Any]) -> None:
        if not action_id.startswith(f"{self.manifest.id}."):
            raise ValueError(f"动作 id 必须以 {self.manifest.id}. 开头：{action_id!r}")
        self.actions[action_id] = handler


class PluginRegistry:
    def __init__(self) -> None:
        self._manifests: dict[str, PluginManifest] = {}
        self._errors: dict[str, str] = {}
        self._hosts: dict[str, PluginHost] = {}

    # ---- 发现 ----
    def scan(self) -> None:
        self._manifests.clear()
        self._errors.clear()
        for path in sorted(plugins_dir().glob("*/plugin.json")):
            try:
                manifest = load_manifest(path)
            except ManifestError as exc:
                self._errors[path.parent.name] = str(exc)
                continue
            folder = path.parent.name
            if folder != manifest.id:
                self._errors[folder] = f"目录名与插件 id 不一致：目录 {folder}、id {manifest.id}"
                continue
            self._manifests[manifest.id] = manifest

    # ---- 启停 ----
    def is_enabled(self, plugin_id: str) -> bool:
        return _load_state().get(plugin_id, DEFAULT_ENABLED)

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        self.scan()
        if plugin_id not in self._manifests and plugin_id not in self._errors:
            return {"ok": False, "error": f"没有这个插件：{plugin_id}"}
        state = _load_state()
        state[plugin_id] = bool(enabled)
        _save_state(state)
        if not enabled:
            self._hosts.pop(plugin_id, None)
        else:
            # 立刻激活一次，错误直接回报给调用方
            error = self._activate(plugin_id)
            if error:
                return {"ok": False, "error": error}
        return {"ok": True, "enabled": bool(enabled)}

    def _activate(self, plugin_id: str) -> str:
        manifest = self._manifests.get(plugin_id)
        if manifest is None:
            return f"没有这个插件：{plugin_id}"
        if plugin_id in self._hosts:
            return ""
        python_entry = manifest.entry.get("python")
        if not python_entry or manifest.root is None:
            self._hosts[plugin_id] = PluginHost(manifest)
            return ""
        path = (manifest.root / python_entry).resolve()
        if not path.is_file():
            return f"入口文件不存在：{python_entry}"
        try:
            spec = importlib.util.spec_from_file_location(f"axonops_plugin_{plugin_id.replace('-', '_')}", path)
            if spec is None or spec.loader is None:
                return f"入口加载失败：{python_entry}"
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            activate = getattr(module, "activate", None)
            if not callable(activate):
                return "入口文件没有 activate(host)"
            host = PluginHost(manifest)
            activate(host)
            self._hosts[plugin_id] = host
            return ""
        except Exception:  # noqa: BLE001 - 插件的异常不该把主程序带崩
            return traceback.format_exc(limit=3)

    # ---- 查询 ----
    def views(self) -> list[PluginView]:
        self.scan()
        state = _load_state()
        views: list[PluginView] = []
        for plugin_id in sorted(self._manifests):
            manifest = self._manifests[plugin_id]
            views.append(
                PluginView(
                    id=manifest.id,
                    name=manifest.name,
                    version=manifest.version,
                    description=manifest.description,
                    enabled=state.get(plugin_id, DEFAULT_ENABLED),
                    contributes=manifest.contributes,
                    permissions=manifest.permissions,
                )
            )
        for folder, error in sorted(self._errors.items()):
            views.append(
                PluginView(
                    id=folder,
                    name=folder,
                    version="-",
                    description="",
                    enabled=False,
                    error=error,
                )
            )
        return views

    def actions(self, plugin_id: str) -> list[str]:
        self.scan()
        host = self._hosts.get(plugin_id)
        return sorted(host.actions) if host else []

    def call_action(self, plugin_id: str, action: str, args: list[Any] | None = None) -> Any:
        self.scan()
        host = self._hosts.get(plugin_id)
        if host is None:
            error = self._activate(plugin_id)
            host = self._hosts.get(plugin_id)
            if host is None:
                raise RuntimeError(error or f"插件没有激活：{plugin_id}")
        handler = host.actions.get(action)
        if handler is None:
            raise KeyError(f"插件 {plugin_id} 没有动作 {action}")
        return handler(*(args or []))


registry = PluginRegistry()
