"""Backend adapter interface for local agent processes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class BackendEvent:
    """Normalized event from a backend agent turn."""

    kind: str  # text | tool | done | error
    text: str = ""
    title: str = ""


class AgentBackend(Protocol):
    async def start(self, cwd: str) -> None: ...

    async def prompt(self, text: str) -> AsyncIterator[BackendEvent]: ...

    async def cancel(self) -> None: ...

    async def close(self) -> None: ...
