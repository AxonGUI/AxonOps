"""`plugin.json` 的解析与校验（对着 contracts/plugin.schema.json）。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "plugin.schema.json"
_validator: Draft202012Validator | None = None


def _get_validator() -> Draft202012Validator:
    global _validator
    if _validator is None:
        schema = json.loads(CONTRACT.read_text(encoding="utf-8"))
        _validator = Draft202012Validator(schema)
    return _validator


class ManifestError(ValueError):
    """清单不合法：消息要能直接显示给用户。"""


@dataclass
class PluginManifest:
    id: str
    name: str
    version: str
    api: str
    contributes: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    author: str = ""
    license: str = ""
    entry: dict[str, str] = field(default_factory=dict)
    permissions: list[str] = field(default_factory=list)
    root: Path | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def load_manifest(path: Path | str) -> PluginManifest:
    """读并校验一个 plugin.json；不合法抛 ManifestError（带第一条错误的位置）。"""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestError(f"读不到清单：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"清单不是合法 JSON：第 {exc.lineno} 行 {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ManifestError("清单必须是 JSON 对象")
    errors = sorted(_get_validator().iter_errors(data), key=lambda err: list(err.path))
    if errors:
        first = errors[0]
        where = "/".join(str(part) for part in first.path) or "(根)"
        raise ManifestError(f"清单不合法：{where}: {first.message}")
    return PluginManifest(
        id=str(data["id"]),
        name=str(data["name"]),
        version=str(data["version"]),
        api=str(data["api"]),
        contributes=dict(data.get("contributes") or {}),
        description=str(data.get("description") or ""),
        author=str(data.get("author") or ""),
        license=str(data.get("license") or ""),
        entry=dict(data.get("entry") or {}),
        permissions=list(data.get("permissions") or []),
        root=path.parent,
        raw=data,
    )
