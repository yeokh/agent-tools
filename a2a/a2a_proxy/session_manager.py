"""One ACP subprocess per A2A contextId."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable

from a2a_proxy.backends.acp_stdio import AcpStdioBackend


BackendFactory = Callable[[], AcpStdioBackend]


class SessionManager:
    """Maps A2A context_id → long-lived ACP backend process."""

    def __init__(self, factory: BackendFactory, *, cwd: str | None = None) -> None:
        self._factory = factory
        self._cwd = cwd or os.getcwd()
        self._sessions: dict[str, AcpStdioBackend] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    async def _lock_for(self, context_id: str) -> asyncio.Lock:
        async with self._guard:
            if context_id not in self._locks:
                self._locks[context_id] = asyncio.Lock()
            return self._locks[context_id]

    async def get_or_create(self, context_id: str) -> AcpStdioBackend:
        lock = await self._lock_for(context_id)
        async with lock:
            existing = self._sessions.get(context_id)
            if existing:
                return existing
            backend = self._factory()
            await backend.start(self._cwd)
            self._sessions[context_id] = backend
            return backend

    async def cancel(self, context_id: str) -> None:
        backend = self._sessions.get(context_id)
        if backend:
            await backend.cancel()

    async def close(self, context_id: str) -> None:
        lock = await self._lock_for(context_id)
        async with lock:
            backend = self._sessions.pop(context_id, None)
            if backend:
                await backend.close()

    async def close_all(self) -> None:
        async with self._guard:
            ids = list(self._sessions.keys())
        for context_id in ids:
            await self.close(context_id)
