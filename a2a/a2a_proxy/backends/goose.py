"""Goose spawn presets for the ACP stdio backend."""

from __future__ import annotations


def goose_cmd(
    *,
    goose: str = "goose",
    builtin: str = "developer",
) -> list[str]:
    cmd = [goose, "acp"]
    if builtin:
        cmd += ["--with-builtin", builtin]
    return cmd
