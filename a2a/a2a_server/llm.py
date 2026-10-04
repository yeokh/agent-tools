"""OpenAI-compatible chat backend for the demo A2A server."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

from openai import AsyncOpenAI


class OpenAICompatAgent:
    """Thin wrapper around Chat Completions (OpenAI or compatible)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = base_url or os.environ.get("OPENAI_BASE_URL") or None
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        if not self.api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is required (cloud OpenAI by default, or any "
                "OpenAI-compatible provider via OPENAI_BASE_URL)."
            )
        kwargs: dict = {"api_key": self.api_key}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        self._client = AsyncOpenAI(**kwargs)

    async def stream(self, user_text: str) -> AsyncIterator[str]:
        stream = await self._client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": user_text}],
            stream=True,
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
