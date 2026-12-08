"""Practice workflow service: workspace preparation, pokeymans container lifecycle, tests, hints."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from needcode.agent.generator import sync_agent_files
from needcode.ai.client import AIClient
from needcode.ai.prompts import build_hint_messages
from needcode.config.store import ConfigStore
from needcode.exceptions import AIError, WorkspaceError
from needcode.models.config import AppConfig, CoachMode
from needcode.models.practice import DraftState, PracticeStatus, SubmissionRecord, TestRunResult
from needcode.models.problem import ProblemSpec
from needcode.paths import NeedCodePaths, get_paths
from needcode.qbank.registry import QBankManager
from needcode.runtime.pokey_runner import PokeyRunner, pod_name_for_problem
from needcode.store.db import PracticeStore


@dataclass
class CleanResult:
    problem_id: str
    stopped_containers: list[str] = field(default_factory=list)
    removed_workspace: Path | None = None
    removed_draft_record: bool = False
    removed_submissions: int = 0


def _copy_tree_contents(src: Path, dst: Path) -> None:
    if not src.is_dir():
        return
    for item in src.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)


def _read_files_map(root: Path, rel_paths: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for rel in rel_paths:
        fpath = root / rel
        if fpath.is_file():
            result[rel] = fpath.read_text(encoding="utf-8", errors="replace")
    return result


class PracticeService:
    """Coordinates QBank, local workspaces, pokeymans containers, SQLite history, and AI hints."""

    def __init__(
        self,
        *,
        paths: NeedCodePaths | None = None,
        config_store: ConfigStore | None = None,
        store: PracticeStore | None = None,
        runner: PokeyRunner | None = None,
    ) -> None:
        self.paths = paths or get_paths()
        self.paths.ensure_dirs()
        self.config_store = config_store or ConfigStore(self.paths)
        self.store = store or PracticeStore(self.paths)
        self._runner = runner

    @property
    def config(self) -> AppConfig:
        return self.config_store.load()

    @property
    def bank(self) -> QBankManager:
        return QBankManager(self.config, self.paths)

    @property
    def runner(self) -> PokeyRunner:
        if self._runner is not None:
            return self._runner
        return PokeyRunner(self.config)

    def resolve_problem_id(self, problem_id: str | None) -> str:
        if problem_id:
            return problem_id
        active = self.store.get_active_problem()
        if not active:
            raise WorkspaceError(
                "No active problem. Specify a problem ID or run `needcode start <problem_id>` first."
            )
        return active

    def workspace_dir_for(self, problem_id: str) -> Path:
        root = self.config_store.resolve_workspace_root(self.config)
        return root / problem_id

    def _populate_workspace(self, problem: ProblemSpec, workspace_dir: Path, *, fresh: bool) -> None:
        workspace_dir.mkdir(parents=True, exist_ok=True)
        if fresh:
            # Clear children in-place to preserve the directory inode (critical when
            # `workspace_dir` is already bind-mounted into a running pokeymans container
            # or opened in an external IDE).
            for child in list(workspace_dir.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()

        if problem.statement_path and problem.statement_path.is_file():
            shutil.copy2(problem.statement_path, workspace_dir / "statement.md")

        # Only populate starter & user_tests if fresh or not yet present (never overwrite user work!)
        if problem.starter_dir and problem.starter_dir.is_dir():
            for item in problem.starter_dir.rglob("*"):
                if item.is_dir():
                    continue
                rel = item.relative_to(problem.starter_dir)
                target = workspace_dir / rel
                if fresh or not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)

        if problem.user_tests_dir and problem.user_tests_dir.is_dir():
            for item in problem.user_tests_dir.rglob("*"):
                if item.is_dir():
                    continue
                rel = item.relative_to(problem.user_tests_dir)
                target = workspace_dir / rel
                if fresh or not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)

    def start(
        self,
        problem_id: str,
        *,
        fresh: bool = False,
        start_container: bool = True,
        recreate_container: bool = False,
    ) -> tuple[ProblemSpec, DraftState]:
        """Prepare workspace, write AGENT.md + pokey.yaml, and bring up pokeymans container."""
        problem = self.bank.get_problem(problem_id)
        workspace_dir = self.workspace_dir_for(problem.id)
        self._populate_workspace(problem, workspace_dir, fresh=fresh)

        pod_name = pod_name_for_problem(problem.id)
        expected_container = f"pokey-{pod_name}-run"

        if start_container:
            container_name = self.runner.ensure_up(
                problem,
                workspace_dir,
                pod_name=pod_name,
                recreate=recreate_container,
            )
        else:
            self.runner.write_pokey_yaml(problem, workspace_dir, pod_name=pod_name)
            container_name = expected_container

        sync_agent_files(
            problem,
            workspace_dir=workspace_dir,
            container_name=container_name,
            agent_config=self.config.agent,
        )

        draft = self.store.upsert_draft(
            problem_id=problem.id,
            source=problem.source,
            workspace_dir=workspace_dir,
            container_name=container_name,
            reset_attempt=fresh,
        )
        return problem, draft

    def resume(self, problem_id: str | None = None) -> tuple[ProblemSpec, DraftState]:
        """Resume an existing draft workspace (ensuring container is up without overwriting code)."""
        pid = self.resolve_problem_id(problem_id)
        existing = self.store.get_draft(pid)
        if existing is None:
            raise WorkspaceError(
                f"No saved draft for {pid!r}. Use `needcode start {pid}` to start practicing."
            )
        return self.start(pid, fresh=False, start_container=True, recreate_container=False)

    def redo(self, problem_id: str | None = None) -> tuple[ProblemSpec, DraftState]:
        """Reset workspace back to clean starter + user_tests while keeping submission history."""
        pid = self.resolve_problem_id(problem_id)
        return self.start(pid, fresh=True, start_container=True, recreate_container=False)

    def _ensure_ready_for_exec(self, problem_id: str | None) -> tuple[ProblemSpec, DraftState]:
        pid = self.resolve_problem_id(problem_id)
        problem = self.bank.get_problem(pid)
        draft = self.store.get_draft(pid)
        if draft is None or not draft.workspace_dir.is_dir():
            return self.start(pid, fresh=False, start_container=True)
        if not self.runner.is_running(draft.container_name):
            container_name = self.runner.ensure_up(problem, draft.workspace_dir)
            draft = self.store.upsert_draft(
                problem_id=problem.id,
                source=problem.source,
                workspace_dir=draft.workspace_dir,
                container_name=container_name,
                reset_attempt=False,
            )
        return problem, draft

    def run_user_tests(self, problem_id: str | None = None) -> tuple[ProblemSpec, DraftState, TestRunResult]:
        problem, draft = self._ensure_ready_for_exec(problem_id)
        result = self.runner.run_user_tests(problem, draft.container_name)
        self.store.touch_draft(problem.id)
        return problem, draft, result

    def check_user_tests(self, problem_id: str | None = None) -> tuple[ProblemSpec, DraftState, TestRunResult]:
        problem, draft = self._ensure_ready_for_exec(problem_id)
        result = self.runner.run_check_user_tests(problem, draft.workspace_dir, draft.container_name)
        self.store.touch_draft(problem.id)
        return problem, draft, result

    def submit(
        self,
        problem_id: str | None = None,
        *,
        notes: str = "",
    ) -> tuple[ProblemSpec, SubmissionRecord, TestRunResult, TestRunResult]:
        """Run user UTs + hidden verify UTs inside pokeymans container and snapshot the submission."""
        problem, draft = self._ensure_ready_for_exec(problem_id)
        user_res = self.runner.run_user_tests(problem, draft.container_name)
        verify_res = self.runner.run_verify_tests(
            problem, draft.workspace_dir, draft.container_name
        )

        elapsed = self.store.compute_elapsed_seconds(draft)
        snapshot_files = list(dict.fromkeys([*problem.solution_files, *problem.user_test_files]))
        if not snapshot_files:
            snapshot_files = [
                str(p.relative_to(draft.workspace_dir))
                for p in draft.workspace_dir.rglob("*")
                if p.is_file()
                and p.name not in {"AGENT.md", "CLAUDE.md", "pokey.yaml", "statement.md"}
                and ".devcontainer" not in p.parts
            ]

        record = self.store.record_submission(
            problem_id=problem.id,
            source=problem.source,
            attempt_number=draft.attempt_number,
            elapsed_seconds=elapsed,
            user_test_passed=user_res.passed,
            verify_test_passed=verify_res.passed,
            user_test_output=user_res.combined_output,
            verify_test_output=verify_res.combined_output,
            workspace_dir=draft.workspace_dir,
            snapshot_files=snapshot_files,
            notes=notes,
        )

        # If solved, refresh AGENT.md to postmortem mode if desired? Keep user's configured mode,
        # user can switch via `needcode agent sync --mode postmortem`.
        return problem, record, user_res, verify_res

    def open_shell(self, problem_id: str | None = None) -> int:
        _, draft = self._ensure_ready_for_exec(problem_id)
        return self.runner.open_shell(draft.workspace_dir)

    def stop(self, problem_id: str | None = None, *, all_containers: bool = False) -> list[str]:
        removed: list[str] = []
        if all_containers:
            for draft in self.store.list_drafts():
                removed.extend(self.runner.stop(draft.workspace_dir))
            return removed

        pid = self.resolve_problem_id(problem_id)
        draft = self.store.get_draft(pid)
        if draft is None:
            raise WorkspaceError(f"No workspace found for {pid!r}.")
        return self.runner.stop(draft.workspace_dir)

    def clean(
        self,
        problem_id: str | None = None,
        *,
        purge_history: bool = False,
    ) -> CleanResult:
        """Stop pokeymans container, remove workspace directory, clear draft record,
        and optionally purge all submission history + snapshots for `problem_id`."""
        pid = self.resolve_problem_id(problem_id)
        draft = self.store.get_draft(pid)
        workspace_dir = draft.workspace_dir if draft is not None else self.workspace_dir_for(pid)
        has_submissions = bool(self.store.list_submissions(problem_id=pid, limit=1))

        if draft is None and not workspace_dir.exists() and not (purge_history and has_submissions):
            raise WorkspaceError(f"Nothing to clean for {pid!r} (no workspace or draft found).")

        stopped: list[str] = []
        if workspace_dir.is_dir():
            stopped = self.runner.stop(workspace_dir)
            shutil.rmtree(workspace_dir)
            removed_ws: Path | None = workspace_dir
        else:
            removed_ws = None

        removed_draft = self.store.delete_draft(pid)
        removed_subs = self.store.delete_submissions(pid) if purge_history else 0

        return CleanResult(
            problem_id=pid,
            stopped_containers=stopped,
            removed_workspace=removed_ws,
            removed_draft_record=removed_draft,
            removed_submissions=removed_subs,
        )

    def sync_agent(
        self,
        problem_id: str | None = None,
        *,
        mode: CoachMode | None = None,
    ) -> list[Path]:
        pid = self.resolve_problem_id(problem_id)
        problem = self.bank.get_problem(pid)
        draft = self.store.get_draft(pid)
        workspace_dir = draft.workspace_dir if draft else self.workspace_dir_for(pid)
        container_name = draft.container_name if draft else f"pokey-{pod_name_for_problem(pid)}-run"
        return sync_agent_files(
            problem,
            workspace_dir=workspace_dir,
            container_name=container_name,
            agent_config=self.config.agent,
            mode_override=mode,
        )

    def get_hint(
        self,
        problem_id: str | None = None,
        *,
        level: int = 1,
        question: str = "",
        prefer_ai: bool = False,
    ) -> tuple[str, str]:
        """Return `(source_label, hint_markdown)`.

        Uses AI API when configured (or when `question` is asked / `level >= 3`).
        Falls back to static `hints.yaml` when AI is not configured for levels 1–3.
        """
        if level < 1 or level > 4:
            raise WorkspaceError("Hint level must be between 1 and 4.")

        pid = self.resolve_problem_id(problem_id)
        problem = self.bank.get_problem(pid)
        draft = self.store.get_draft(pid)
        workspace_dir = draft.workspace_dir if draft else self.workspace_dir_for(pid)

        # Static hints lookup
        static_hints: dict[str, str] = {}
        if problem.hints_path and problem.hints_path.is_file():
            raw = yaml.safe_load(problem.hints_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                static_hints = {str(k): str(v) for k, v in raw.items()}

        ai_configured = bool(self.config.ai.api_key.strip())
        use_ai = ai_configured and (prefer_ai or bool(question.strip()) or level >= 3)

        if not use_ai and level <= 3:
            key = f"level{level}"
            if key in static_hints and static_hints[key].strip():
                return ("static hints.yaml", static_hints[key].strip())

        if not ai_configured:
            if level == 4 and problem.reference_dir and problem.reference_dir.is_dir():
                blocks = []
                for ref_file in sorted(problem.reference_dir.rglob("*")):
                    if ref_file.is_file():
                        rel = ref_file.relative_to(problem.reference_dir)
                        content = ref_file.read_text(encoding="utf-8", errors="replace")
                        blocks.append(f"### Reference: `{rel}`\n```{problem.language}\n{content}\n```")
                return ("reference solution (offline)", "\n\n".join(blocks))
            raise AIError(
                "AI API key is not configured and no static hint is available for this level. "
                "Configure AI via `needcode config set ai.base_url ...` and `needcode config set ai.api_key ...`."
            )

        statement = ""
        if problem.statement_path and problem.statement_path.is_file():
            statement = problem.statement_path.read_text(encoding="utf-8", errors="replace")

        user_code = _read_files_map(workspace_dir, problem.solution_files) if workspace_dir.is_dir() else {}
        user_tests = _read_files_map(workspace_dir, problem.user_test_files) if workspace_dir.is_dir() else {}
        ref_code: dict[str, str] = {}
        if level >= 4 and problem.reference_dir and problem.reference_dir.is_dir():
            for ref_file in sorted(problem.reference_dir.rglob("*")):
                if ref_file.is_file():
                    rel = str(ref_file.relative_to(problem.reference_dir))
                    ref_code[rel] = ref_file.read_text(encoding="utf-8", errors="replace")

        messages = build_hint_messages(
            problem,
            statement=statement,
            level=level,
            user_code=user_code,
            user_tests=user_tests,
            reference_code=ref_code,
            question=question,
        )
        reply = AIClient(self.config.ai).chat(messages)
        return (f"AI ({self.config.ai.model})", reply)
