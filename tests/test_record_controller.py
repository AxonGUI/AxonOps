"""记录控制器：新建 → 列表 → 保存（HTML）→ 重开一致 → 删除。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from axonops.record.controller import DocumentController


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    return tmp_path


def test_create_list_open_delete(home: Path) -> None:
    controller = DocumentController()
    created = controller.create("交换机巡检")
    assert created["ok"] is True
    doc_id = str(created["id"])

    assert [item["id"] for item in controller.list()] == [doc_id]

    html = "<h1>巡检</h1><p>端口 <strong>Gi0/1</strong> up</p>"
    saved = controller.save(doc_id, "交换机巡检（补）", html)
    assert saved["ok"] is True

    opened = controller.open(doc_id)
    assert opened["html"] == html
    assert opened["title"] == "交换机巡检（补）"

    removed = controller.delete(doc_id)
    assert removed == {"ok": True, "removed": True}
    assert controller.list() == []
    assert not any((home / "records").glob("*.mdoc"))


def test_delete_missing_is_not_an_error(home: Path) -> None:
    controller = DocumentController()
    assert controller.delete("deadbeef0000") == {"ok": True, "removed": False}


def test_bad_id_is_rejected(home: Path) -> None:
    controller = DocumentController()
    result = controller.delete("../../etc/passwd")
    assert result["ok"] is False
    assert "非法文档 id" in result["error"]


def test_corrupt_file_is_skipped_in_listing(home: Path) -> None:
    controller = DocumentController()
    controller.create("好文档")
    (home / "records" / "broken.mdoc").write_text("{not json", encoding="utf-8")
    ids = [item["id"] for item in controller.list()]
    assert len(ids) == 1
    assert os.path.exists(home / "records" / "broken.mdoc")
