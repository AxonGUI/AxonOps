"""`.mdoc` 文档：源码格式 + 保存/读取。

格式（v1）：

    {"v": 1, "id": "...", "title": "...", "created": "...", "updated": "...",
     "blocks": [{"kind": "paragraph", "text": "..."}, ...]}

M0 只做「存得住、读回来一样」，块类型与富文本在 M2 补。
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1
# 历史版本上限：再多也没有阅读价值，还会让 .mdoc 无限膨胀
MAX_VERSIONS = 30


@dataclass
class Block:
    kind: str
    text: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "text": self.text}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Block:
        return cls(kind=str(data.get("kind", "paragraph")), text=str(data.get("text", "")))


@dataclass
class Document:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = "未命名记录"
    blocks: list[Block] = field(default_factory=list)
    # M2 起富文本以整篇 HTML 存（TipTap 的模型）；blocks 保留给 M0 的纯文本与迁移
    html: str = ""
    # 纯文本副本：版本 diff 用它（对 HTML 做 diff 全是标签噪音）
    text: str = ""
    # 历史版本：每次保存前把「保存之前的样子」记一条（最多 MAX_VERSIONS 条）
    versions: list[dict[str, Any]] = field(default_factory=list)
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    updated: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    def to_json(self) -> dict[str, Any]:
        return {
            "v": FORMAT_VERSION,
            "id": self.id,
            "title": self.title,
            "created": self.created,
            "updated": self.updated,
            "blocks": [block.to_json() for block in self.blocks],
            "html": self.html,
            "text": self.text,
            "versions": self.versions,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Document:
        version = data.get("v")
        if version != FORMAT_VERSION:
            raise ValueError(f"不支持的 .mdoc 版本：{version}（本程序只认 {FORMAT_VERSION}）")
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            title=str(data.get("title") or "未命名记录"),
            blocks=[Block.from_json(item) for item in data.get("blocks") or []],
            html=str(data.get("html") or ""),
            text=str(data.get("text") or ""),
            versions=[item for item in data.get("versions") or [] if isinstance(item, dict)],
            created=str(data.get("created") or ""),
            updated=str(data.get("updated") or ""),
        )

    def snapshot(self) -> None:
        """把当前内容记成一个历史版本（在覆盖之前调用）。

        只在内容真的变了的时候记：反复按保存不该刷出一屏无意义的版本。
        """
        if not self.html and not self.text:
            return
        last = self.versions[-1] if self.versions else None
        if last is not None and last.get("html") == self.html and last.get("text") == self.text:
            return
        self.versions.append({"at": self.updated, "html": self.html, "text": self.text})
        if len(self.versions) > MAX_VERSIONS:
            del self.versions[: len(self.versions) - MAX_VERSIONS]

    def append(self, kind: str, text: str) -> Block:
        block = Block(kind=kind, text=text)
        self.blocks.append(block)
        return block


def wal_for(path: Path) -> Path:
    return Path(path).with_suffix(".mdoc.wal")


def save(document: Document, path: Path) -> Path:
    """写前日志 + 原子替换。

    先写 `<name>.mdoc.wal`（同一份内容）再 `os.replace`，替换成功后删掉日志。
    进程在两步之间被杀，下次 `listing()`/`load()` 会用日志补回——宁可重写一遍，
    也不要出现「文件半截」这种把记录直接弄丢的情况。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.updated = datetime.now(UTC).isoformat(timespec="seconds")
    payload = json.dumps(document.to_json(), ensure_ascii=False, indent=2)
    wal = wal_for(path)
    _write_atomic(wal, payload)
    _write_atomic(path, payload)
    with contextlib.suppress(OSError):
        wal.unlink()
    return path


def _write_atomic(path: Path, payload: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".mdoc-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def recover(path: Path) -> bool:
    """日志补写：日志存在且主文件缺失/更旧时用它恢复，返回是否动过文件。"""
    path = Path(path)
    wal = wal_for(path)
    if not wal.exists():
        return False
    try:
        payload = wal.read_text(encoding="utf-8")
        json.loads(payload)  # 半截日志不认
    except (OSError, json.JSONDecodeError):
        with contextlib.suppress(OSError):
            wal.unlink()
        return False
    stale = not path.exists() or wal.stat().st_mtime > path.stat().st_mtime
    if stale:
        _write_atomic(path, payload.rstrip("\n"))
    with contextlib.suppress(OSError):
        wal.unlink()
    return stale


def load(path: Path) -> Document:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Document.from_json(data)


def new(title: str = "未命名记录") -> Document:
    return Document(title=title)


def records_dir() -> Path:
    """所有 `.mdoc` 放一处：`AXONOPS_HOME/records`（测试可整体替换）。"""
    from ..paths import state_dir

    path = state_dir() / "records"
    path.mkdir(parents=True, exist_ok=True)
    return path


def path_for(doc_id: str) -> Path:
    # doc_id 只允许十六进制与短横，防止 ../ 这类越界
    if not doc_id or any(ch not in "0123456789abcdef-" for ch in doc_id):
        raise ValueError(f"非法文档 id：{doc_id!r}")
    return records_dir() / f"{doc_id}.mdoc"


def listing() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for wal in records_dir().glob("*.mdoc.wal"):
        recover(wal.with_suffix(""))
    for path in sorted(records_dir().glob("*.mdoc"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            doc = load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue  # 坏文件不让整个列表挂掉
        items.append(
            {
                "id": doc.id,
                "title": doc.title,
                "updated": doc.updated,
                "path": str(path),
            }
        )
    return items
