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


def _write_plugin(root: Path, plugin_id: str, extra: dict[str, object] | None = None) -> Path:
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


def _make_zip(path: Path, files: dict[str, str], prefix: str = "") -> Path:
    import zipfile

    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(f"{prefix}{name}", content)
    return path


def test_install_zip_and_uninstall(home: Path) -> None:
    archive = _make_zip(
        home / "demo.zip",
        {
            "plugin.json": json.dumps(
                {
                    "id": "fromzip",
                    "name": "FromZip",
                    "version": "1.0.0",
                    "api": "1",
                    "contributes": {},
                    "entry": {"python": "main.py", "web": "index.js"},
                }
            ),
            "main.py": "def activate(host):\n    host.register_action('fromzip.ping', lambda: 'pong')\n",
        },
        prefix="fromzip-1.0.0/",
    )
    registry = PluginRegistry()
    result = registry.install_zip(str(archive))
    assert result["ok"] is True, result
    assert [view.id for view in registry.views()] == ["fromzip"]
    assert registry.call_action("fromzip", "fromzip.ping") == "pong"
    assert registry.uninstall("fromzip")["ok"] is True
    assert registry.views() == []


def test_install_zip_rejects_path_traversal(home: Path) -> None:
    archive = _make_zip(home / "evil.zip", {"../../evil.txt": "x", "plugin.json": "{}"})
    result = PluginRegistry().install_zip(str(archive))
    assert result["ok"] is False
    assert "越界路径" in result["error"]


def test_install_zip_requires_manifest(home: Path) -> None:
    archive = _make_zip(home / "empty.zip", {"readme.txt": "nothing"})
    result = PluginRegistry().install_zip(str(archive))
    assert result["ok"] is False
    assert "plugin.json" in result["error"]


def test_install_zip_refuses_overwrite_without_replace(home: Path) -> None:
    manifest = json.dumps({"id": "dup", "name": "Dup", "version": "1.0.0", "api": "1", "contributes": {}})
    first = _make_zip(home / "dup.zip", {"plugin.json": manifest})
    registry = PluginRegistry()
    assert registry.install_zip(str(first))["ok"] is True
    assert registry.install_zip(str(first))["ok"] is False
    assert registry.install_zip(str(first), replace=True)["ok"] is True


def test_permission_gate(home: Path) -> None:
    from axonops.plugins.registry import PermissionDenied, PluginHost

    manifest = load_manifest(_write_plugin(home, "perm") / "plugin.json")
    host = PluginHost(manifest)
    assert host.has("network") is False
    with pytest.raises(PermissionDenied) as excinfo:
        host.require("network")
    assert "没有声明权限" in str(excinfo.value)

    declared_folder = _write_plugin(home, "perm2", {"permissions": ["network"]})
    declared = PluginHost(load_manifest(declared_folder / "plugin.json"))
    declared.require("network")  # 不抛
    assert declared.has("network") is True


def test_web_scripts_only_for_enabled_plugins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Web 渲染器：只给启用的插件、只读插件目录内的文件、超限跳过。"""
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))

    from axonops.plugins.registry import PluginRegistry

    plugin_dir = tmp_path / "plugins" / "pretty"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        '{"id":"pretty","name":"P","version":"1.0.0","api":"1","contributes":{},"entry":{"web":"renderer.js"}}',
        encoding="utf-8",
    )
    (plugin_dir / "renderer.js").write_text("AXON_TEST_MARKER", encoding="utf-8")
    reg = PluginRegistry()

    scripts = reg.web_scripts()
    assert [item["id"] for item in scripts] == ["pretty"]
    assert "AXON_TEST_MARKER" in scripts[0]["source"]

    assert reg.set_enabled("pretty", False)["ok"] is True
    assert reg.web_scripts() == []

    # 越界路径：entry.web 指到插件目录之外，必须读不到
    reg.set_enabled("pretty", True)
    outside = tmp_path / "secret.js"
    outside.write_text("SECRET", encoding="utf-8")
    (plugin_dir / "plugin.json").write_text(
        '{"id":"pretty","name":"P","version":"1.0.0","api":"1","contributes":{},"entry":{"web":"../../secret.js"}}',
        encoding="utf-8",
    )
    reg2 = PluginRegistry()
    assert reg2.web_scripts() == []
