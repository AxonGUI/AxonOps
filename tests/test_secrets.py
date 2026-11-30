"""钥匙串不可用时要「明确说不支持」，不能吞掉、也不能落明文。"""

from __future__ import annotations

import keyring
import pytest

from axonops import secrets


def test_fail_backend_is_reported_as_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    # keyring 自己的「没有可用后端」就是 keyring.backends.fail.Keyring
    monkeypatch.setattr(keyring, "get_keyring", lambda: keyring.backends.fail.Keyring())
    assert secrets.available() is False
    assert secrets.save_password(1, "pw") is False
    assert secrets.load_password(1) is None


def test_memory_backend_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}

    class _Memory(keyring.backend.KeyringBackend):
        priority = 1

        def get_password(self, service: str, username: str) -> str | None:
            return store.get((service, username))

        def set_password(self, service: str, username: str, password: str) -> None:
            store[(service, username)] = password

        def delete_password(self, service: str, username: str) -> None:
            store.pop((service, username), None)

    monkeypatch.setattr(keyring, "get_keyring", lambda: _Memory())
    assert secrets.available() is True
    assert secrets.save_password(7, "s3cret") is True
    assert secrets.load_password(7) == "s3cret"
    secrets.delete_password(7)
    assert secrets.load_password(7) is None
