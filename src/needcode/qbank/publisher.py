"""Publish verified problem directories into local QBank or a git QBank branch."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import yaml

from needcode.exceptions import QBankError
from needcode.qbank.registry import load_problem_from_dir, scan_problems_in_bank_dir


def rebuild_catalog(bank_dir: Path, *, branch: str = "QBank") -> Path:
    """Regenerate `catalog.yaml` from all `problems/*/problem.yaml` folders."""
    bank_dir.mkdir(parents=True, exist_ok=True)
    problems_dir = bank_dir / "problems"
    entries: list[dict] = []

    if problems_dir.is_dir():
        for child in sorted(problems_dir.iterdir()):
            if child.is_dir() and (child / "problem.yaml").is_file():
                spec = load_problem_from_dir(child, source="local")
                entries.append(spec.to_catalog_entry(f"problems/{child.name}"))

    payload = {
        "version": "1",
        "branch": branch,
        "problems": entries,
    }
    catalog_path = bank_dir / "catalog.yaml"
    catalog_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return catalog_path


def publish_problem_to_dir(
    draft_dir: Path,
    target_bank_dir: Path,
    *,
    branch: str = "QBank",
    overwrite: bool = True,
) -> Path:
    """Copy a problem draft into `<target_bank_dir>/problems/<id>` and refresh `catalog.yaml`."""
    spec = load_problem_from_dir(draft_dir, source="local")
    dest_dir = target_bank_dir / "problems" / spec.id

    if dest_dir.exists():
        if not overwrite:
            raise QBankError(f"Problem {spec.id!r} already exists in {target_bank_dir}")
        shutil.rmtree(dest_dir)

    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        draft_dir,
        dest_dir,
        ignore=shutil.ignore_patterns(".verification.json", "__pycache__", "*.pyc", ".git"),
    )
    rebuild_catalog(target_bank_dir, branch=branch)
    return dest_dir


def publish_problem_to_git_repo(
    draft_dir: Path,
    repo_dir: Path,
    *,
    branch: str = "QBank",
    push: bool = False,
) -> tuple[Path, str]:
    """Commit a verified problem onto `branch` in a git checkout (worktree-safe)."""
    spec = load_problem_from_dir(draft_dir, source="local")

    def _git(args: list[str], cwd: Path) -> str:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(cwd),
                check=True,
                capture_output=True,
                text=True,
            )
            return proc.stdout.strip()
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise QBankError(f"Git error ({' '.join(args)}): {stderr or exc}") from exc

    current_branch = _git(["symbolic-ref", "--short", "HEAD"], repo_dir)
    if current_branch != branch:
        raise QBankError(
            f"Target git directory {repo_dir} is on branch {current_branch!r}, expected {branch!r}. "
            f"Checkout {branch!r} or use a git worktree for {branch!r}."
        )

    dest = publish_problem_to_dir(draft_dir, repo_dir, branch=branch, overwrite=True)
    _git(["add", f"problems/{spec.id}", "catalog.yaml"], repo_dir)
    status = _git(["status", "--porcelain"], repo_dir)
    commit_sha = ""
    if status:
        _git(["commit", "-m", f"qbank: publish problem {spec.id}"], repo_dir)
        commit_sha = _git(["rev-parse", "--short=7", "HEAD"], repo_dir)
        if push:
            _git(["push", "origin", branch], repo_dir)
    else:
        commit_sha = _git(["rev-parse", "--short=7", "HEAD"], repo_dir)
    return dest, commit_sha


def _validate_problem_id(problem_id: str) -> str:
    cleaned = problem_id.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or cleaned in {".", ".."} or ".." in cleaned:
        raise QBankError(f"Invalid problem ID: {problem_id!r}")
    return cleaned


def remove_problem_from_dir(
    problem_id: str,
    target_bank_dir: Path,
    *,
    branch: str = "QBank",
) -> Path:
    """Remove `<target_bank_dir>/problems/<problem_id>` and rebuild `catalog.yaml`."""
    pid = _validate_problem_id(problem_id)
    target_dir = target_bank_dir / "problems" / pid
    if not target_dir.is_dir():
        raise QBankError(f"Problem {pid!r} not found in {target_bank_dir / 'problems'}")
    shutil.rmtree(target_dir)
    rebuild_catalog(target_bank_dir, branch=branch)
    return target_dir


def remove_problem_from_git_repo(
    problem_id: str,
    repo_dir: Path,
    *,
    branch: str = "QBank",
    push: bool = False,
) -> tuple[Path, str]:
    """Remove a problem from `branch` in a git checkout, rebuild catalog, and commit."""
    pid = _validate_problem_id(problem_id)

    def _git(args: list[str], cwd: Path) -> str:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(cwd),
                check=True,
                capture_output=True,
                text=True,
            )
            return proc.stdout.strip()
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise QBankError(f"Git error ({' '.join(args)}): {stderr or exc}") from exc

    current_branch = _git(["symbolic-ref", "--short", "HEAD"], repo_dir)
    if current_branch != branch:
        raise QBankError(
            f"Target git directory {repo_dir} is on branch {current_branch!r}, expected {branch!r}. "
            f"Checkout {branch!r} or use a git worktree for {branch!r}."
        )

    removed = remove_problem_from_dir(pid, repo_dir, branch=branch)
    _git(["add", "-A", f"problems/{pid}", "catalog.yaml"], repo_dir)
    status = _git(["status", "--porcelain"], repo_dir)
    if status:
        _git(["commit", "-m", f"qbank: remove problem {pid}"], repo_dir)
        commit_sha = _git(["rev-parse", "--short=7", "HEAD"], repo_dir)
        if push:
            _git(["push", "origin", branch], repo_dir)
    else:
        commit_sha = _git(["rev-parse", "--short=7", "HEAD"], repo_dir)
    return removed, commit_sha
