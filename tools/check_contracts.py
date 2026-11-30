"""契约守门：schema 能自校验、示例能过 schema、错误码表自洽。

CI 里跑这个；它红了就意味着「文档/示例/实现三者的契约漂移了」。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import jsonschema

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS = ROOT / "contracts"


def load(name: str) -> dict[str, Any]:
    data = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{name} 顶层必须是对象"
    return data


def check_schemas() -> list[str]:
    problems: list[str] = []
    for schema_file in sorted(CONTRACTS.glob("*.schema.json")):
        schema = json.loads(schema_file.read_text(encoding="utf-8"))
        try:
            jsonschema.Draft202012Validator.check_schema(schema)
        except jsonschema.SchemaError as exc:  # pragma: no cover - 只在坏 schema 时触发
            problems.append(f"{schema_file.name}: schema 非法：{exc.message}")
    return problems


def check_examples() -> list[str]:
    problems: list[str] = []
    event_schema: Any = load("operation-event.schema.json")
    plugin_schema: Any = load("plugin.schema.json")
    for path in sorted((CONTRACTS / "examples").glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        schema = plugin_schema if path.stem == "plugin" else event_schema
        try:
            jsonschema.validate(doc, schema)
        except jsonschema.ValidationError as exc:
            where = "/".join(str(p) for p in exc.absolute_path) or "<root>"
            problems.append(f"{path.name}: {where}: {exc.message}")
    return problems


def check_errors() -> list[str]:
    problems: list[str] = []
    doc = load("errors.json")
    seen: set[str] = set()
    for item in doc["codes"]:
        code = item["code"]
        if code in seen:
            problems.append(f"errors.json: 重复错误码 {code}")
        seen.add(code)
        if not re.fullmatch(r"AX-[A-Z]{2,3}-\d{2}", code):
            problems.append(f"errors.json: 错误码格式不对 {code}")
        if item["code"].split("-")[1] not in doc["families"]:
            problems.append(f"errors.json: {code} 的家族不在 families 里")
        if not item.get("action"):
            problems.append(f"errors.json: {code} 没有给用户动作")
    return problems


def check_reference_sync() -> list[str]:
    """docs/14 里的 kind 表必须能过 event schema 的正则，避免文档与契约脱节。"""
    problems: list[str] = []
    ref = ROOT / "docs" / "14-reference.md"
    if not ref.exists():
        return problems
    schema = load("operation-event.schema.json")
    pattern = re.compile(schema["properties"]["kind"]["pattern"])
    for raw in ref.read_text(encoding="utf-8").splitlines():
        for kind in re.findall(
            r"`((?:command|output|transfer|test-run|test-case|ai-|session|plugin\.)[a-z0-9./-]*)`",
            raw,
        ):
            if "/" not in kind and kind not in {"command", "output", "transfer", "session"}:
                continue
            if not pattern.fullmatch(kind.replace("plugin.<id>", "plugin.demo.snapshot")):
                problems.append(f"docs/14-reference.md: kind `{kind}` 不匹配 schema 正则")
    return problems


def main() -> int:
    problems = check_schemas() + check_examples() + check_errors() + check_reference_sync()
    if problems:
        print(f"契约检查失败：{len(problems)} 处")
        for p in problems:
            print("  -", p)
        return 1
    examples = len(list((CONTRACTS / "examples").glob("*.json")))
    codes = len(load("errors.json")["codes"])
    print(f"契约检查通过：2 个 schema、{examples} 个示例、{codes} 个错误码")
    return 0


if __name__ == "__main__":
    sys.exit(main())
