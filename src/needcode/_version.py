"""Version resolution helper (mirrors pokeymans git-tag + commit SHA scheme)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

BASE_VERSION = "0.1.0"


def _run_git(repo_root: Path, args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def resolve_git_version(repo_root: Path) -> tuple[str, str | None, bool]:
    """Return `(pep440_version, short_sha, is_dirty)` for the repo."""
    sha = _run_git(repo_root, ["rev-parse", "--short=7", "HEAD"])
    status = _run_git(repo_root, ["status", "--porcelain"])
    dirty = bool(status)

    tag = _run_git(repo_root, ["describe", "--tags", "--abbrev=0"])
    base = BASE_VERSION
    if tag:
        cleaned = tag.lstrip("vV")
        if re.match(r"^\d+\.\d+\.\d+", cleaned):
            base = cleaned

    if sha:
        local_parts = [f"g{sha}"]
        if dirty:
            local_parts.append("dirty")
        return f"{base}+{'.'.join(local_parts)}", sha, dirty
    return base, None, dirty


def get_version() -> str:
    try:
        from needcode import _build_info  # type: ignore[attr-defined]

        return str(_build_info.VERSION)
    except ImportError:
        pass
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists():
        version, _, _ = resolve_git_version(root)
        return version
    return BASE_VERSION
