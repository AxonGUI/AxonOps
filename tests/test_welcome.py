"""首次启动标记：只看标记与开关，不建真窗口。"""

from __future__ import annotations

from pathlib import Path

import pytest

from axonops import welcome


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AXONOPS_HOME", str(tmp_path))
    monkeypatch.delenv("AXONOPS_SKIP_WELCOME", raising=False)
    return tmp_path


def test_needs_welcome_until_marked(home: Path) -> None:
    assert welcome.needs_welcome() is True
    welcome.mark_welcomed()
    assert (home / "welcomed").is_file()
    assert welcome.needs_welcome() is False


def test_skip_switch_does_not_write_marker(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AXONOPS_SKIP_WELCOME", "1")
    assert welcome.needs_welcome() is False
    assert not (home / "welcomed").exists()


def test_summary_points_at_real_paths(home: Path) -> None:
    text = welcome.summary()
    assert str(home) in text
    assert "plugins" in text
    assert "签名" in text
