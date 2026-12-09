"""Unit tests for NeedCode core modules (config, QBank, store, AGENT.md, services)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from needcode._version import resolve_git_version
from needcode.agent.generator import render_agent_md
from needcode.ai.prompts import extract_json_object
from needcode.config.store import ConfigStore
from needcode.exceptions import AuthoringError, QBankError, WorkspaceError
from needcode.models.config import AgentConfig, CoachMode
from needcode.models.practice import PracticeStatus, TestRunResult
from needcode.models.problem import ProblemSpec
from needcode.paths import get_paths
from needcode.qbank.publisher import (
    publish_problem_to_dir,
    remove_problem_from_dir,
    remove_problem_from_git_repo,
)
from needcode.qbank.registry import QBankManager
from needcode.runtime.pokey_runner import PokeyRunner
from needcode.services.author import AuthorService
from needcode.services.practice import PracticeService
from needcode.store.db import PracticeStore


class FakeRunner(PokeyRunner):
    """In-memory runner double for fast deterministic unit testing."""

    def __init__(self, config, *, user_pass: bool = True, verify_pass: bool = True):
        super().__init__(config)
        self.user_pass = user_pass
        self.verify_pass = verify_pass
        self.running: set[str] = set()
        self.calls: list[str] = []

    def ensure_up(self, problem, workspace_dir, *, pod_name=None, recreate=False) -> str:
        self.write_pokey_yaml(problem, workspace_dir, pod_name=pod_name)
        cname = f"pokey-{pod_name or problem.id}-run"
        self.running.add(cname)
        self.calls.append(f"up:{cname}")
        return cname

    def is_running(self, container_name: str) -> bool:
        return container_name in self.running

    def stop(self, workspace_dir: Path) -> list[str]:
        stopped = sorted(self.running)
        self.running.clear()
        return stopped

    def run_user_tests(self, problem: ProblemSpec, container_name: str) -> TestRunResult:
        self.calls.append(f"user_test:{problem.id}")
        return TestRunResult(
            kind="user_test",
            passed=self.user_pass,
            exit_code=0 if self.user_pass else 1,
            stdout="user test ok" if self.user_pass else "user test fail",
            stderr="",
            duration_seconds=0.1,
        )

    def run_verify_tests(self, problem: ProblemSpec, workspace_dir: Path, container_name: str) -> TestRunResult:
        self.calls.append(f"verify_test:{problem.id}")
        return TestRunResult(
            kind="verify_test",
            passed=self.verify_pass,
            exit_code=0 if self.verify_pass else 1,
            stdout="verify ok" if self.verify_pass else "verify fail",
            stderr="",
            duration_seconds=0.2,
        )

    def run_check_user_tests(self, problem: ProblemSpec, workspace_dir: Path, container_name: str) -> TestRunResult:
        self.calls.append(f"check_ut:{problem.id}")
        return TestRunResult(
            kind="check_ut",
            passed=True,
            exit_code=0,
            stdout="reference passed user tests",
            stderr="",
            duration_seconds=0.1,
        )

    def run_author_pair(self, problem, *, code_dir, tests_dir, test_command, container_name, kind):
        self.calls.append(f"author:{kind}")
        if kind == "author_starter_verify":
            return TestRunResult(kind=kind, passed=False, exit_code=1, stdout="NotImplementedError", stderr="", duration_seconds=0.05)
        return TestRunResult(kind=kind, passed=True, exit_code=0, stdout="OK", stderr="", duration_seconds=0.05)


class NeedCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="needcode_unit_")
        self.root = Path(self.tmp.name)
        self.paths = get_paths(self.root)
        self.paths.ensure_dirs()
        self.config_store = ConfigStore(self.paths)
        self.config_store.init(force=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_config_dotted_set_and_sources(self) -> None:
        self.config_store.set_value("ai.base_url", "https://example.local/v1")
        self.config_store.set_value("ai.api_key", "sk-secret-1234")
        self.config_store.set_value("agent.coach_mode", "pair")
        self.config_store.set_value("docker.command_timeout_seconds", "90")
        self.config_store.add_qbank_source("team", "https://example.local/qbank.git", "custom-branch")

        cfg = self.config_store.load()
        self.assertEqual(cfg.ai.base_url, "https://example.local/v1")
        self.assertEqual(cfg.ai.api_key, "sk-secret-1234")
        self.assertEqual(cfg.agent.coach_mode, CoachMode.PAIR)
        self.assertEqual(cfg.docker.command_timeout_seconds, 90)
        self.assertTrue(any(s.name == "team" and s.branch == "custom-branch" for s in cfg.qbank_sources))

        self.config_store.remove_qbank_source("team")
        cfg2 = self.config_store.load()
        self.assertFalse(any(s.name == "team" for s in cfg2.qbank_sources))

    def test_author_manual_verify_publish_and_qbank_git_sync(self) -> None:
        cfg = self.config_store.load()
        runner = FakeRunner(cfg)
        author = AuthorService(paths=self.paths, config_store=self.config_store, runner=runner)

        spec = author.create_manual_draft("sample-py", language="python", difficulty="easy")
        self.assertEqual(spec.id, "sample-py")
        self.assertEqual(spec.env.base_image, "python")

        cpp_spec = author.create_manual_draft("sample-cpp", language="cpp", difficulty="easy")
        self.assertEqual(cpp_spec.env.base_image, "cpp")
        self.assertEqual(cfg.docker.base_images_branch, "code-env")
        self.assertEqual(cfg.docker.default_base_image_for("cuda"), "cuda")
        self.assertEqual(cpp_spec.env.apt, [])
        self.assertEqual(cpp_spec.build_files, ["CMakeLists.txt"])
        self.assertIn("cmake", cpp_spec.commands.user_test)
        self.assertTrue((cpp_spec.starter_dir / "CMakeLists.txt").is_file())
        self.assertIn("gtest/gtest.h", (cpp_spec.user_tests_dir / "test_user.cpp").read_text(encoding="utf-8"))
        self.assertFalse(author.is_verified("sample-py"))

        report = author.verify_draft("sample-py")
        self.assertTrue(report.passed)
        self.assertTrue(author.is_verified("sample-py"))

        # Publish to local QBank
        dest, sha = author.publish_draft("sample-py")
        self.assertEqual(sha, "")
        self.assertTrue((dest / "problem.yaml").is_file())
        self.assertTrue((self.paths.local_qbank_dir / "catalog.yaml").is_file())

        # Create a real local git repo with a QBank branch and sync from it
        git_bank = self.root / "remote_qbank_repo"
        git_bank.mkdir()
        subprocess.run(["git", "init", "-b", "QBank"], cwd=str(git_bank), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@needcode.local"], cwd=str(git_bank), check=True)
        subprocess.run(["git", "config", "user.name", "NeedCode Test"], cwd=str(git_bank), check=True)
        publish_problem_to_dir(spec.root_dir, git_bank, branch="QBank")
        subprocess.run(["git", "add", "."], cwd=str(git_bank), check=True)
        subprocess.run(["git", "commit", "-m", "seed"], cwd=str(git_bank), check=True, capture_output=True)

        self.config_store.remove_qbank_source("official")
        self.config_store.add_qbank_source("localgit", str(git_bank), "QBank")
        mgr = QBankManager(self.config_store.load(), self.paths)
        synced = mgr.sync_all()
        self.assertEqual(len(synced), 1)
        self.assertEqual(synced[0][2], 1)

        listed = mgr.list_problems(language="python", search="sample")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].id, "sample-py")

    def test_practice_isolation_submit_history_and_diff(self) -> None:
        cfg = self.config_store.load()
        runner = FakeRunner(cfg, user_pass=True, verify_pass=False)
        author = AuthorService(paths=self.paths, config_store=self.config_store, runner=runner)
        author.create_manual_draft("two-sum-demo", language="python")
        author.verify_draft("two-sum-demo")
        author.publish_draft("two-sum-demo")

        store = PracticeStore(self.paths)
        practice = PracticeService(
            paths=self.paths,
            config_store=self.config_store,
            store=store,
            runner=runner,
        )

        problem, draft = practice.start("two-sum-demo")
        self.assertTrue((draft.workspace_dir / "solution.py").is_file())
        self.assertTrue((draft.workspace_dir / "test_user.py").is_file())
        self.assertTrue((draft.workspace_dir / "AGENT.md").is_file())
        self.assertTrue((draft.workspace_dir / "CLAUDE.md").is_file())
        self.assertTrue((draft.workspace_dir / "pokey.yaml").is_file())
        # Verify hidden tests and reference NEVER leak into workspace
        self.assertFalse((draft.workspace_dir / "test_verify.py").exists())
        self.assertFalse((draft.workspace_dir / "verify_tests").exists())
        self.assertFalse((draft.workspace_dir / "reference").exists())

        # First submission fails verify
        _, sub1, _, _ = practice.submit("two-sum-demo")
        self.assertFalse(sub1.overall_passed)
        self.assertEqual(store.status_map()["two-sum-demo"], PracticeStatus.DRAFT)

        # Modify solution and submit passing attempt
        (draft.workspace_dir / "solution.py").write_text("def solve(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
        runner.verify_pass = True
        _, sub2, _, _ = practice.submit("two-sum-demo")
        self.assertTrue(sub2.overall_passed)
        self.assertEqual(store.status_map()["two-sum-demo"], PracticeStatus.SOLVED)

        diff = store.diff_submissions(sub1.id, sub2.id)
        self.assertIn("return x * 2", diff)

        # Static hint works offline
        source_label, hint = practice.get_hint("two-sum-demo", level=1)
        self.assertIn("static", source_label)
        self.assertTrue(len(hint) > 5)

        # Redo resets solution file and increments attempt
        _, draft2 = practice.redo("two-sum-demo")
        self.assertEqual(draft2.attempt_number, 2)
        self.assertIn("NotImplementedError", (draft2.workspace_dir / "solution.py").read_text(encoding="utf-8"))

    def test_agent_md_modes_and_json_extract(self) -> None:
        spec = ProblemSpec(
            id="two-sum-py",
            title="Two Sum",
            language="python",
            solution_files=["solution.py"],
            user_test_files=["test_user.py"],
        )
        strict_md = render_agent_md(
            spec,
            workspace_dir=Path("/tmp/ws"),
            container_name="pokey-nc-two-sum-py-run",
            agent_config=AgentConfig(coach_mode=CoachMode.STRICT),
        )
        self.assertIn("STRICT COACH", strict_md)
        self.assertIn("DO NOT", strict_md)

        parsed = extract_json_object('Here is the draft:\n```json\n{"id": "demo", "title": "Demo"}\n```')
        self.assertEqual(parsed["id"], "demo")

    def test_cleanup_author_delete_bank_remove_and_practice_clean(self) -> None:
        cfg = self.config_store.load()
        runner = FakeRunner(cfg, user_pass=True, verify_pass=True)
        author = AuthorService(paths=self.paths, config_store=self.config_store, runner=runner)

        # 1. Create, verify, publish to local QBank and to a git QBank repo, then delete draft
        spec = author.create_manual_draft("cleanup-demo", language="python")
        author.verify_draft("cleanup-demo")
        author.publish_draft("cleanup-demo")

        git_bank = self.root / "qbank_remove_repo"
        git_bank.mkdir()
        subprocess.run(["git", "init", "-b", "QBank"], cwd=str(git_bank), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@needcode.local"], cwd=str(git_bank), check=True)
        subprocess.run(["git", "config", "user.name", "NeedCode Test"], cwd=str(git_bank), check=True)
        author.publish_draft("cleanup-demo", git_repo_dir=git_bank, branch="QBank")

        deleted_draft = author.delete_draft("cleanup-demo")
        self.assertFalse(deleted_draft.exists())
        with self.assertRaises(AuthoringError):
            author.delete_draft("cleanup-demo")

        # 2. Practice start + submit, then clean (keep history first, then purge history)
        store = PracticeStore(self.paths)
        practice = PracticeService(
            paths=self.paths,
            config_store=self.config_store,
            store=store,
            runner=runner,
        )
        _, draft = practice.start("cleanup-demo")
        _, sub, _, _ = practice.submit("cleanup-demo")
        self.assertTrue(draft.workspace_dir.is_dir())
        self.assertTrue(sub.snapshot_dir.is_dir())
        self.assertEqual(store.get_active_problem(), "cleanup-demo")

        clean1 = practice.clean("cleanup-demo", purge_history=False)
        self.assertEqual(clean1.problem_id, "cleanup-demo")
        self.assertTrue(len(clean1.stopped_containers) == 1)
        self.assertFalse(draft.workspace_dir.exists())
        self.assertTrue(clean1.removed_draft_record)
        self.assertIsNone(store.get_active_problem())
        # Submission history preserved when purge_history=False
        self.assertEqual(len(store.list_submissions(problem_id="cleanup-demo")), 1)
        self.assertTrue(sub.snapshot_dir.is_dir())

        clean2 = practice.clean("cleanup-demo", purge_history=True)
        self.assertEqual(clean2.removed_submissions, 1)
        self.assertEqual(len(store.list_submissions(problem_id="cleanup-demo")), 0)
        self.assertFalse(sub.snapshot_dir.exists())
        with self.assertRaises(WorkspaceError):
            practice.clean("cleanup-demo", purge_history=True)

        # 3. Remove from local QBank & git QBank repo and verify catalog.yaml is refreshed
        removed_local = remove_problem_from_dir("cleanup-demo", self.paths.local_qbank_dir, branch="local")
        self.assertFalse(removed_local.exists())
        self.assertNotIn("cleanup-demo", (self.paths.local_qbank_dir / "catalog.yaml").read_text(encoding="utf-8"))
        with self.assertRaises(QBankError):
            remove_problem_from_dir("cleanup-demo", self.paths.local_qbank_dir, branch="local")

        removed_git, sha = remove_problem_from_git_repo("cleanup-demo", git_bank, branch="QBank", push=False)
        self.assertFalse(removed_git.exists())
        self.assertTrue(bool(sha))
        self.assertNotIn("cleanup-demo", (git_bank / "catalog.yaml").read_text(encoding="utf-8"))
        log_out = subprocess.run(
            ["git", "log", "-1", "--pretty=%s"], cwd=str(git_bank), check=True, capture_output=True, text=True
        ).stdout.strip()
        self.assertEqual(log_out, "qbank: remove problem cleanup-demo")

    def test_version_resolution_from_sdist_pkg_info_and_git_tag(self) -> None:
        # 1. Unpacked sdist without .git must preserve version from PKG-INFO
        sdist_dir = self.root / "unpacked_sdist"
        sdist_dir.mkdir()
        (sdist_dir / "PKG-INFO").write_text(
            "Metadata-Version: 2.1\nName: needcode\nVersion: 0.1.1+g1234abc\n",
            encoding="utf-8",
        )
        ver, sha, dirty = resolve_git_version(sdist_dir)
        self.assertEqual(ver, "0.1.1+g1234abc")
        self.assertEqual(sha, "1234abc")
        self.assertFalse(dirty)

        (sdist_dir / "PKG-INFO").write_text(
            "Metadata-Version: 2.1\nName: needcode\nVersion: 0.2.0+gdeadbee.dirty\n",
            encoding="utf-8",
        )
        ver2, sha2, dirty2 = resolve_git_version(sdist_dir)
        self.assertEqual(ver2, "0.2.0+gdeadbee.dirty")
        self.assertEqual(sha2, "deadbee")
        self.assertTrue(dirty2)

        # 2. Real git repo with annotated v0.1.1 tag resolves 0.1.1+g<sha>
        repo = self.root / "tagged_repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@needcode.local"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.name", "NeedCode Test"], cwd=str(repo), check=True)
        (repo / "README.md").write_text("hi\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "tag", "-a", "v0.1.1", "-m", "Release v0.1.1"], cwd=str(repo), check=True)
        head_sha = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            cwd=str(repo),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        ver3, sha3, dirty3 = resolve_git_version(repo)
        self.assertEqual(ver3, f"0.1.1+g{head_sha}")
        self.assertEqual(sha3, head_sha)
        self.assertFalse(dirty3)


if __name__ == "__main__":
    unittest.main()
