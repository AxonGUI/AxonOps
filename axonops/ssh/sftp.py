"""SFTP 传输：256KB 分块 + 断点续传。

分块大小与终端帧上限（32KB）是两件事：终端要低延迟，传输要吞吐，
256KB 是 spike 里试出来在 2MB/s 量级上不亏的档位。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import asyncssh

from .session import SshBackend

CHUNK = 256 * 1024
Progress = Callable[[int, int], None]


class SshSftp:
    """挂在一条已建立连接上的 SFTP 客户端（同步门面）。"""

    def __init__(self, backend: SshBackend, chunk: int = CHUNK) -> None:
        self.backend = backend
        self.chunk = chunk
        self._sftp: asyncssh.SFTPClient | None = None
        if backend.conn is None:
            raise OSError("SSH 未连接")

    async def _client(self) -> asyncssh.SFTPClient:
        if self._sftp is None:
            conn = self.backend.conn
            if conn is None:
                raise OSError("SSH 未连接")
            self._sftp = await conn.start_sftp_client()
        return self._sftp

    def _run(self, coro: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self.backend.loop).result(timeout=600)

    def upload(
        self, local: Path | str, remote: str, progress: Progress | None = None
    ) -> dict[str, Any]:
        return dict(self._run(self._upload(Path(local), remote, progress)))

    def download(
        self, remote: str, local: Path | str, progress: Progress | None = None
    ) -> dict[str, Any]:
        return dict(self._run(self._download(remote, Path(local), progress)))

    async def _upload(
        self, local: Path, remote: str, progress: Progress | None
    ) -> dict[str, Any]:
        sftp = await self._client()
        size = local.stat().st_size
        offset = 0
        try:
            existing = await sftp.stat(remote)
            offset = min(int(existing.size or 0), size)  # 断点：远端已有的部分不重传
        except (asyncssh.SFTPNoSuchFile, asyncssh.SFTPError):
            offset = 0
        async with sftp.open(remote, "ab" if offset else "wb", encoding=None) as handle:
            sent = offset
            with local.open("rb") as source:
                source.seek(offset)
                while True:
                    block = source.read(self.chunk)
                    if not block:
                        break
                    await handle.write(block)
                    sent += len(block)
                    if progress:
                        progress(sent, size)
        return {"bytes": size, "resumed_from": offset, "remote": remote}

    async def _download(
        self, remote: str, local: Path, progress: Progress | None
    ) -> dict[str, Any]:
        sftp = await self._client()
        info = await sftp.stat(remote)
        size = int(info.size or 0)
        offset = local.stat().st_size if local.exists() else 0
        offset = min(offset, size)
        local.parent.mkdir(parents=True, exist_ok=True)
        async with sftp.open(remote, "rb", encoding=None) as handle:
            if offset:
                await handle.seek(offset)
            received = offset
            with local.open("ab" if offset else "wb") as target:
                while True:
                    block = await handle.read(self.chunk)
                    if not block:
                        break
                    data = block.encode() if isinstance(block, str) else block
                    target.write(data)
                    received += len(data)
                    if progress:
                        progress(received, size)
        return {"bytes": size, "resumed_from": offset, "local": str(local)}

    def close(self) -> None:
        if self._sftp is not None:
            self._sftp.exit()
            self._sftp = None
