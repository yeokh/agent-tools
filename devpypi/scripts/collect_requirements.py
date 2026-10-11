#!/usr/bin/env python3
"""Collect requirement files and detect CPython versions for pip download."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

from packaging.specifiers import InvalidSpecifier, SpecifierSet

CANDIDATES = ("3.8", "3.9", "3.10", "3.11", "3.12", "3.13")
DEFAULT_VERSIONS = ("3.11", "3.12")
MARKER_RE = re.compile(
    r"""python(?:_full)?_version\s*(===|==|!=|<=|>=|<|>)\s*['\"]([0-9.]+)['\"]""",
    re.IGNORECASE,
)


def versions_from_requires(spec: str) -> set[str]:
    spec = spec.strip()
    if not spec:
        return set()
    try:
        spec_set = SpecifierSet(spec)
    except InvalidSpecifier:
        return set()
    return {v for v in CANDIDATES if spec_set.contains(v)}


def versions_from_marker_ops(ops: list[tuple[str, str]]) -> set[str]:
    if not ops:
        return set()
    matched: set[str] = set()
    for op, raw in ops:
        ver = raw.strip()
        major_minor = ".".join(ver.split(".")[:2])
        if op in {"==", "==="}:
            if major_minor in CANDIDATES:
                matched.add(major_minor)
            continue
        try:
            spec_set = SpecifierSet(f"{op}{ver}")
        except InvalidSpecifier:
            continue
        matched.update(v for v in CANDIDATES if spec_set.contains(v))
    return matched


def iter_requirement_files(req_dir: Path) -> list[Path]:
    files: list[Path] = []
    if not req_dir.is_dir():
        return files
    for path in sorted(req_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        if path.suffix.lower() in {".txt", ".in"}:
            files.append(path)
        elif path.name == "pyproject.toml":
            files.append(path)
    return files


def deps_from_pyproject(path: Path) -> tuple[list[str], set[str]]:
    deps: list[str] = []
    versions: set[str] = set()
    if tomllib is None:
        print(f"Skipping {path}: tomllib/tomli not available", file=sys.stderr)
        return deps, versions
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    project = data.get("project") or {}
    requires = project.get("requires-python")
    if isinstance(requires, str):
        versions.update(versions_from_requires(requires))
    for item in project.get("dependencies") or []:
        if isinstance(item, str) and item.strip():
            deps.append(item.strip())
    extras = project.get("optional-dependencies") or {}
    if isinstance(extras, dict):
        for extra_deps in extras.values():
            for item in extra_deps or []:
                if isinstance(item, str) and item.strip():
                    deps.append(item.strip())
    return deps, versions


def choose_versions(requires_versions: set[str], marker_versions: set[str], override: str) -> list[str]:
    if override:
        return [v.strip() for v in override.replace(",", " ").split() if v.strip()]
    if requires_versions and marker_versions:
        selected = requires_versions & marker_versions
        if not selected:
            selected = requires_versions | marker_versions
    else:
        selected = requires_versions | marker_versions
    if selected:
        return [v for v in CANDIDATES if v in selected]
    return list(DEFAULT_VERSIONS)


def main() -> int:
    req_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/requirements")
    out_req = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/combined-requirements.txt")
    out_py = Path(sys.argv[3] if len(sys.argv) > 3 else "/tmp/python-versions.txt")
    override = os.environ.get("PYTHON_VERSIONS", "").strip()

    req_lines: list[str] = []
    requires_versions: set[str] = set()
    marker_ops: list[tuple[str, str]] = []

    for path in iter_requirement_files(req_dir):
        if path.name == "pyproject.toml":
            deps, versions = deps_from_pyproject(path)
            req_lines.extend(deps)
            requires_versions.update(versions)
            for dep in deps:
                marker_ops.extend(MARKER_RE.findall(dep))
            continue
        text = path.read_text(encoding="utf-8")
        req_lines.append(f"-r {path}")
        marker_ops.extend(MARKER_RE.findall(text))

    marker_versions = versions_from_marker_ops(marker_ops)

    out_req.parent.mkdir(parents=True, exist_ok=True)
    unique_reqs: list[str] = []
    seen: set[str] = set()
    for line in req_lines:
        if line in seen:
            continue
        seen.add(line)
        unique_reqs.append(line)
    out_req.write_text("\n".join(unique_reqs) + ("\n" if unique_reqs else ""), encoding="utf-8")

    versions = choose_versions(requires_versions, marker_versions, override)

    out_py.write_text("\n".join(versions) + ("\n" if versions else ""), encoding="utf-8")
    print(f"Wrote {out_req} ({len(unique_reqs)} requirement entries)")
    print(f"Python versions: {' '.join(versions) if versions else '(none)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
