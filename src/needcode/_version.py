"""Version resolution helper (mirrors pokeymans git-tag + commit SHA scheme)."""

from __future__ import annotations

import importlib.metadata
import re
import subprocess
from email.parser import Parser
from pathlib import Path

BASE_VERSION = "0.1.1"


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


def _read_pkg_info_version(repo_root: Path) -> tuple[str, str | None, bool] | None:
    """Read version metadata from an unpacked sdist's `PKG-INFO` when `.git` is absent."""
    pkg_info = repo_root / "PKG-INFO"
    if not pkg_info.is_file():
        return None
    try:
        headers = Parser().parsestr(pkg_info.read_text(encoding="utf-8"))
    except OSError:
        return None
    version = (headers.get("Version") or "").strip()
    if not version or version.upper() == "UNKNOWN":
        return None

    sha: str | None = None
    dirty = False
    if "+" in version:
        _, _, local = version.partition("+")
        match = re.search(r"(?:^|\.)g([0-9a-fA-F]+)(?:\.|$)", local)
        if match:
            sha = match.group(1)
        dirty = "dirty" in local.split(".")
    return version, sha, dirty


def resolve_git_version(repo_root: Path) -> tuple[str, str | None, bool]:
    """Return `(pep440_version, short_sha, is_dirty)` for a git checkout or unpacked sdist."""
    if (repo_root / ".git").exists():
        sha = _run_git(repo_root, ["rev-parse", "--short=7", "HEAD"])
        status = _run_git(repo_root, ["status", "--porcelain"])
        dirty = bool(status)

        tag = _run_git(repo_root, ["describe", "--tags", "--exact-match", "HEAD"])
        if not tag:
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

    pkg_info_ver = _read_pkg_info_version(repo_root)
    if pkg_info_ver is not None:
        return pkg_info_ver

    return BASE_VERSION, None, False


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
    try:
        return importlib.metadata.version("needcode")
    except importlib.metadata.PackageNotFoundError:
        return BASE_VERSION
