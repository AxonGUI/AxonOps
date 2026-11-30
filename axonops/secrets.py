"""密码存储：能进系统钥匙串就进，进不去就明确说不支持（不落明文）。"""

from __future__ import annotations

import contextlib
from typing import cast

SERVICE = "AxonOps"


def _keyring() -> object | None:
    try:
        import keyring

        backend = keyring.get_keyring()
        # fail.Keyring 是 keyring 的「没有可用后端」实现，名字就说得很清楚
        if type(backend).__module__.startswith("keyring.backends.fail"):
            return None
        return cast("object", keyring)
    except Exception:  # noqa: BLE001 - 没有 keyring 或后端坏掉都按不可用处理
        return None


def available() -> bool:
    return _keyring() is not None


def save_password(conn_id: int, password: str) -> bool:
    kr = _keyring()
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE, f"conn:{conn_id}", password)  # type: ignore[attr-defined]
        return True
    except Exception:  # noqa: BLE001
        return False


def load_password(conn_id: int) -> str | None:
    kr = _keyring()
    if kr is None:
        return None
    try:
        value = kr.get_password(SERVICE, f"conn:{conn_id}")  # type: ignore[attr-defined]
        return value if isinstance(value, str) else None
    except Exception:  # noqa: BLE001
        return None


def delete_password(conn_id: int) -> None:
    kr = _keyring()
    if kr is None:
        return
    # 本来就没有这条时会抛，属正常情况
    with contextlib.suppress(Exception):
        kr.delete_password(SERVICE, f"conn:{conn_id}")  # type: ignore[attr-defined]
