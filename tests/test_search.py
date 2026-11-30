"""FTS5 全文检索：标题与正文都算，片段带 <mark>。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("AXONOPS_HOME", tempfile.mkdtemp(prefix="axonops-search-"))

from axonops.record import search, store


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    return tmp_path


def _make(title: str, body: str) -> store.Document:
    document = store.new(title)
    document.html = f"<p>{body}</p>"
    store.save(document, store.path_for(document.id))
    return document


def test_finds_body_and_title(home: Path) -> None:
    first = _make("交换机巡检", "Gi0/1 is up，端口正常")
    _make("数据库备份", "pg_dump 每天 02:00 执行")
    hits = search.search("Gi0/1")
    assert [hit["id"] for hit in hits] == [first.id]
    assert "<mark>Gi0/1</mark>" in hits[0]["snippet"]
    assert search.search("交换机")[0]["id"] == first.id


def test_chinese_prefix_match(home: Path) -> None:
    document = _make("端口状态", "交换机端口 Gi0/2 处于 down 状态")
    assert search.search("端口")[0]["id"] == document.id


def test_deleted_document_leaves_index(home: Path) -> None:
    document = _make("临时", "唯一关键词 zzqqxx")
    assert search.search("zzqqxx")
    store.path_for(document.id).unlink()
    assert search.search("zzqqxx") == []


def test_blank_query_returns_nothing(home: Path) -> None:
    _make("随便", "内容")
    assert search.search("   ") == []


def test_punctuation_does_not_raise(home: Path) -> None:
    _make("引号", '内容 "双引号" 与 AND OR NOT')
    assert isinstance(search.search('"'), list)
    assert isinstance(search.search("AND OR"), list)
