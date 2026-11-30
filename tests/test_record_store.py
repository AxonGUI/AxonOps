"""`.mdoc` 存储的回归：往返、追加、原子写、中文与换行。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axonops.record import store


def test_roundtrip(tmp_path: Path) -> None:
    doc = store.new("巡检记录")
    doc.append("text", "第一段\n第二段")
    doc.append("code", "ssh -V")
    path = store.save(doc, tmp_path / "a.mdoc")

    loaded = store.load(path)
    assert loaded.title == "巡检记录"
    assert [b.text for b in loaded.blocks] == ["第一段\n第二段", "ssh -V"]
    assert loaded.id == doc.id


def test_save_is_atomic_and_leaves_no_temp(tmp_path: Path) -> None:
    path = tmp_path / "b.mdoc"
    store.save(store.new("x"), path)
    assert path.is_file()
    assert list(tmp_path.glob(".mdoc-*")) == []


def test_unicode_and_crlf_normalized(tmp_path: Path) -> None:
    doc = store.new("中文标题 ✓")
    doc.append("text", "行一\r\n行二")
    path = store.save(doc, tmp_path / "c.mdoc")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["title"] == "中文标题 ✓"
    # 写入时统一 \n，避免 Windows/Linux 之间 diff 噪声
    assert "\r" not in path.read_text(encoding="utf-8")


def test_load_rejects_garbage(tmp_path: Path) -> None:
    path = tmp_path / "bad.mdoc"
    path.write_text('{"v": 99}', encoding="utf-8")
    with pytest.raises(ValueError):
        store.load(path)
