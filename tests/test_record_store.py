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


def test_wal_recovers_missing_document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟「写完日志、还没替换文件就被杀」：下次 listing 用日志补回。"""
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    document = store.new("崩溃前")
    document.html = "<p>还在</p>"
    path = store.path_for(document.id)
    payload = store.json.dumps(document.to_json(), ensure_ascii=False, indent=2)
    store._write_atomic(store.wal_for(path), payload)  # 只写日志，不写主文件
    assert not path.exists()
    assert [item["id"] for item in store.listing()] == [document.id]
    assert path.exists()
    assert not store.wal_for(path).exists()
    assert store.load(path).html == "<p>还在</p>"
