"""插件：清单校验、发现、启停、宿主动作。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("AXONOPS_HOME", tempfile.mkdtemp(prefix="axonops-plugins-"))

from axonops.plugins.manifest import ManifestError, load_manifest
from axonops.plugins.registry import PluginRegistry


def _write_plugin(root: Path, plugin_id: str, extra: dict | None = None) -> Path:
    folder = root / "plugins" / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": plugin_id,
        "name": plugin_id.title(),
        "version": "1.0.0",
        "api": "1",
        "description": "演示插件",
        "contributes": {"commands": [{"id": "greet", "title": "打招呼"}]},
    }
    manifest.update(extra or {})
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    return tmp_path


def test_valid_manifest_loads(home: Path) -> None:
    _write_plugin(home, "hello")
    manifest = load_manifest(home / "plugins" / "hello" / "plugin.json")
    assert manifest.id == "hello"
    assert manifest.contributes["commands"][0]["id"] == "greet"


def test_missing_required_field_is_reported(home: Path) -> None:
    folder = _write_plugin(home, "broken")
    data = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    data.pop("version")
    (folder / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ManifestError) as excinfo:
        load_manifest(folder / "plugin.json")
    assert "version" in str(excinfo.value)


def test_bad_api_version_rejected(home: Path) -> None:
    folder = _write_plugin(home, "old", {"api": "0.9"})
    with pytest.raises(ManifestError):
        load_manifest(folder / "plugin.json")


def test_registry_lists_enabled_by_default(home: Path) -> None:
    _write_plugin(home, "alpha")
    registry = PluginRegistry()
    views = registry.views()
    assert [view.id for view in views] == ["alpha"]
    assert views[0].enabled is True


def test_disable_persists(home: Path) -> None:
    _write_plugin(home, "beta")
    first = PluginRegistry()
    assert first.set_enabled("beta", False)["ok"] is True
    assert PluginRegistry().views()[0].enabled is False
    first.set_enabled("beta", True)
    assert PluginRegistry().views()[0].enabled is True


def test_folder_name_must_match_id(home: Path) -> None:
    folder = home / "plugins" / "wrong-folder"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps({"id": "other", "name": "X", "version": "1.0.0", "api": "1", "contributes": {}}),
        encoding="utf-8",
    )
    views = PluginRegistry().views()
    assert views[0].error
    assert "不一致" in views[0].error


def test_python_entry_registers_action(home: Path) -> None:
    folder = _write_plugin(home, "greeter", {"entry": {"python": "main.py", "web": "index.js"}})
    (folder / "main.py").write_text(
        "def activate(host):\n"
        "    host.register_action('greeter.hello', lambda name='world': f'hi {name}')\n",
        encoding="utf-8",
    )
    registry = PluginRegistry()
    assert registry.set_enabled("greeter", True)["ok"] is True
    assert registry.actions("greeter") == ["greeter.hello"]
    assert registry.call_action("greeter", "greeter.hello", ["axon"]) == "hi axon"


def test_plugin_action_id_must_be_namespaced(home: Path) -> None:
    folder = _write_plugin(home, "sneaky", {"entry": {"python": "main.py", "web": "index.js"}})
    (folder / "main.py").write_text(
        "def activate(host):\n    host.register_action('other.thing', lambda: 1)\n", encoding="utf-8"
    )
    registry = PluginRegistry()
    result = registry.set_enabled("sneaky", True)
    assert result["ok"] is False
    assert "必须以 sneaky." in result["error"]
