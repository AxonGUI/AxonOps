"""从 contracts/*.schema.json 生成两端契约代码；`--check` 只比对不写。

规则：
- 生成物提交入库（读者不用先跑生成）；
- CI 跑 `--check`，生成物与 schema 不一致即红——这样「schema 改了、代码没跟」当场暴露。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS = ROOT / "contracts"
OUT_DIR = ROOT / "axonops" / "contracts"

TARGETS = {
    "operation-event.schema.json": "operation_event.py",
    "plugin.schema.json": "plugin.py",
}

ERRORS_PY = '''"""由 tools/gen_contracts.py 从 contracts/errors.json 生成，不要手改。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ErrorInfo:
    code: str
    message: str
    action: str


FAMILIES: dict[str, str] = {families}

ERRORS: dict[str, ErrorInfo] = {errors}


def describe(code: str) -> str:
    """给用户看的完整句子：代码 + 现象 + 该做什么。"""
    info = ERRORS.get(code)
    if info is None:
        return code
    return f"{{info.code}} {{info.message}}。{{info.action}}"
'''


def _run_codegen(schema: Path, target: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "datamodel_code_generator",
            "--input",
            str(schema),
            "--input-file-type",
            "jsonschema",
            "--output",
            str(target),
            "--output-model-type",
            "typing.TypedDict",
            "--target-python-version",
            "3.12",
            "--use-standard-collections",
            "--use-union-operator",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        check=True,
        cwd=ROOT,
    )


def _errors_py() -> str:
    doc = json.loads((CONTRACTS / "errors.json").read_text(encoding="utf-8"))
    families = {k: v for k, v in doc["families"].items()}
    errors = {item["code"]: item for item in doc["codes"]}
    lines = []
    for code, item in errors.items():
        lines.append(f'    "{code}": ErrorInfo({code!r}, {item["message"]!r}, {item["action"]!r}),')
    return ERRORS_PY.format(
        families=json.dumps(families, ensure_ascii=False, indent=4, sort_keys=True),
        errors="{\n" + "\n".join(lines) + "\n}",
    )


def generate() -> dict[Path, str]:
    tmp = Path(tempfile.mkdtemp(prefix="axonops-contracts-"))
    produced: dict[Path, str] = {}
    for schema_name, out_name in TARGETS.items():
        tmp_out = tmp / out_name
        _run_codegen(CONTRACTS / schema_name, tmp_out)
        text = tmp_out.read_text(encoding="utf-8")
        # 生成器会在头部写 schemas 路径等绝对信息，统一成相对路径，保证跨机器可比
        text = text.replace(str(CONTRACTS), "contracts")
        produced[OUT_DIR / out_name] = text
    produced[OUT_DIR / "errors.py"] = _errors_py()
    return produced


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只比对，不写")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    produced = generate()
    stale: list[str] = []
    for path, text in produced.items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(path.relative_to(ROOT).as_posix())
        else:
            path.write_text(text, encoding="utf-8")
            print("写入", path.relative_to(ROOT).as_posix())

    if stale:
        print("生成物过期（schema 改了但代码没重生成）：")
        for s in stale:
            print("  -", s)
        print("修复：.venv/bin/python tools/gen_contracts.py")
        return 1
    if args.check:
        print(f"契约代码与 schema 一致（{len(produced)} 个文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
