"""Git-backed QBank registry (mirrors pokeymans BaseImageRegistry) + multi-source manager."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import yaml

from needcode.exceptions import ProblemNotFoundError, QBankError
from needcode.models.config import AppConfig, QBankSource
from needcode.models.problem import ProblemSpec
from needcode.paths import NeedCodePaths, get_paths


def load_problem_from_dir(problem_dir: Path, *, source: str = "local") -> ProblemSpec:
    """Parse `<problem_dir>/problem.yaml` into a `ProblemSpec`."""
    yaml_path = problem_dir / "problem.yaml"
    if not yaml_path.is_file():
        raise QBankError(f"Missing problem.yaml in {problem_dir}")
    try:
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise QBankError(f"Failed to read {yaml_path}: {exc}") from exc
    if not isinstance(data, dict) or not data.get("id"):
        raise QBankError(f"Malformed problem.yaml (missing `id`): {yaml_path}")
    return ProblemSpec.from_dict(data, source=source, root_dir=problem_dir.resolve())


def scan_problems_in_bank_dir(bank_dir: Path, *, source: str) -> list[ProblemSpec]:
    """Load problems from `catalog.yaml` if present, or scan `problems/*/problem.yaml`."""
    if not bank_dir.exists():
        return []

    catalog_path = bank_dir / "catalog.yaml"
    specs: list[ProblemSpec] = []
    seen_ids: set[str] = set()

    if catalog_path.is_file():
        try:
            raw = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise QBankError(f"Failed to parse {catalog_path}: {exc}") from exc
        entries = raw.get("problems") or []
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("path"):
                    continue
                pdir = (bank_dir / str(entry["path"])).resolve()
                if (pdir / "problem.yaml").is_file():
                    spec = load_problem_from_dir(pdir, source=source)
                    if spec.id not in seen_ids:
                        specs.append(spec)
                        seen_ids.add(spec.id)

    problems_root = bank_dir / "problems"
    if problems_root.is_dir():
        for child in sorted(problems_root.iterdir()):
            if child.is_dir() and (child / "problem.yaml").is_file():
                spec = load_problem_from_dir(child, source=source)
                if spec.id not in seen_ids:
                    specs.append(spec)
                    seen_ids.add(spec.id)

    return specs


class QBankRegistry:
    """Clones and caches a single git `(url, branch)` QBank source."""

    def __init__(self, source: QBankSource, cache_root: Path) -> None:
        self.source = source
        digest = hashlib.sha256(
            f"{source.url}#{source.branch}".encode("utf-8")
        ).hexdigest()[:12]
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in source.name)
        self.cache_dir = cache_root / f"{safe_name}-{digest}"

    def _run_git(self, args: list[str], cwd: Path | None = None) -> str:
        cmd = ["git", *args]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd) if cwd else None,
                check=True,
                capture_output=True,
                text=True,
            )
            return proc.stdout.strip()
        except FileNotFoundError as exc:
            raise QBankError("`git` binary not found in PATH.") from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or "").strip()
            raise QBankError(
                f"Git sync failed for source {self.source.name!r} "
                f"({self.source.url}#{self.source.branch}): {stderr or exc}"
            ) from exc

    def is_synced(self) -> bool:
        return (self.cache_dir / ".git").exists()

    def sync(self, *, force: bool = False) -> Path:
        """Clone or update the configured QBank branch into `self.cache_dir`."""
        git_dir = self.cache_dir / ".git"
        if not git_dir.exists():
            self.cache_dir.parent.mkdir(parents=True, exist_ok=True)
            self._run_git(
                [
                    "clone",
                    "--branch",
                    self.source.branch,
                    "--single-branch",
                    "--depth",
                    "1",
                    self.source.url,
                    str(self.cache_dir),
                ]
            )
            return self.cache_dir

        if force or not (self.cache_dir / "catalog.yaml").is_file():
            self._run_git(
                ["fetch", "--depth", "1", "origin", self.source.branch],
                cwd=self.cache_dir,
            )
            self._run_git(["reset", "--hard", "FETCH_HEAD"], cwd=self.cache_dir)
        return self.cache_dir

    def load_problems(self, *, auto_sync: bool = False) -> list[ProblemSpec]:
        if not self.is_synced():
            if auto_sync:
                self.sync(force=False)
            else:
                return []
        return scan_problems_in_bank_dir(self.cache_dir, source=self.source.name)


class QBankManager:
    """Aggregates local personal problems + all configured git QBank sources."""

    def __init__(self, config: AppConfig, paths: NeedCodePaths | None = None) -> None:
        self.config = config
        self.paths = paths or get_paths()

    def registries(self) -> list[QBankRegistry]:
        return [
            QBankRegistry(src, self.paths.qbanks_cache_dir)
            for src in self.config.qbank_sources
            if src.enabled
        ]

    def sync_all(self, *, source_name: str | None = None) -> list[tuple[str, Path, int]]:
        """Sync enabled QBank git sources and return `(name, cache_dir, problem_count)`."""
        results: list[tuple[str, Path, int]] = []
        matched = False
        for reg in self.registries():
            if source_name and reg.source.name != source_name:
                continue
            matched = True
            cache_dir = reg.sync(force=True)
            problems = reg.load_problems(auto_sync=False)
            results.append((reg.source.name, cache_dir, len(problems)))

        if source_name and not matched:
            raise QBankError(f"QBank source {source_name!r} not found or disabled.")
        return results

    def list_problems(
        self,
        *,
        search: str | None = None,
        difficulty: str | None = None,
        language: str | None = None,
        tag: str | None = None,
        source: str | None = None,
        auto_sync: bool = False,
    ) -> list[ProblemSpec]:
        """Return deduplicated problems (local overrides remote with same ID)."""
        by_id: dict[str, ProblemSpec] = {}

        # Load remote sources in configured order first
        for reg in self.registries():
            if source and reg.source.name != source:
                continue
            for spec in reg.load_problems(auto_sync=auto_sync):
                by_id[spec.id] = spec

        # Local personal QBank takes precedence if user customized/published locally
        if not source or source == "local":
            for spec in scan_problems_in_bank_dir(self.paths.local_qbank_dir, source="local"):
                by_id[spec.id] = spec

        problems = sorted(by_id.values(), key=lambda p: (p.id.lower(), p.source))

        if search:
            needle = search.strip().lower()
            problems = [
                p
                for p in problems
                if needle in p.id.lower()
                or needle in p.title.lower()
                or needle in p.summary.lower()
                or any(needle in t.lower() for t in p.tags)
            ]
        if difficulty:
            target_diff = difficulty.strip().lower()
            problems = [p for p in problems if p.difficulty.value == target_diff]
        if language:
            target_lang = language.strip().lower()
            problems = [p for p in problems if p.language.lower() == target_lang]
        if tag:
            target_tag = tag.strip().lower()
            problems = [p for p in problems if target_tag in [t.lower() for t in p.tags]]

        return problems

    def get_problem(self, problem_id: str, *, auto_sync: bool = False) -> ProblemSpec:
        for spec in self.list_problems(auto_sync=auto_sync):
            if spec.id == problem_id:
                return spec
        raise ProblemNotFoundError(
            f"Problem {problem_id!r} not found. Run `needcode bank sync` or `needcode bank list`."
        )

    def get_variants(self, problem_id: str) -> tuple[ProblemSpec | None, list[ProblemSpec], list[ProblemSpec]]:
        """Return `(parent, siblings, children)` for a problem."""
        all_problems = self.list_problems(auto_sync=False)
        by_id = {p.id: p for p in all_problems}
        if problem_id not in by_id:
            raise ProblemNotFoundError(f"Problem {problem_id!r} not found.")

        current = by_id[problem_id]
        parent = by_id.get(current.parent_id) if current.parent_id else None
        children = [p for p in all_problems if p.parent_id == current.id]
        siblings = [
            p
            for p in all_problems
            if current.parent_id and p.parent_id == current.parent_id and p.id != current.id
        ]
        return parent, siblings, children
