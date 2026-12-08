"""Problem authoring workflow: manual template, AI draft generation, refinement, verification, publishing."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from needcode.ai.client import AIClient
from needcode.ai.prompts import (
    build_generate_messages,
    build_refine_messages,
    extract_json_object,
)
from needcode.config.store import ConfigStore
from needcode.exceptions import AuthoringError
from needcode.models.config import AppConfig
from needcode.models.practice import TestRunResult
from needcode.models.problem import (
    Difficulty,
    ProblemCommands,
    ProblemEnv,
    ProblemSpec,
)
from needcode.paths import NeedCodePaths, get_paths
from needcode.qbank.publisher import publish_problem_to_dir, publish_problem_to_git_repo
from needcode.qbank.registry import QBankManager, load_problem_from_dir
from needcode.runtime.pokey_runner import PokeyRunner


def _slugify(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")
    return cleaned or "custom-problem"


def _write_files_map(root: Path, files: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        safe_rel = Path(rel)
        if safe_rel.is_absolute() or ".." in safe_rel.parts:
            raise AuthoringError(f"Unsafe relative file path in draft: {rel!r}")
        target = root / safe_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _read_dir_files(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for item in sorted(root.rglob("*")):
        if item.is_file():
            out[str(item.relative_to(root))] = item.read_text(encoding="utf-8", errors="replace")
    return out


@dataclass
class DraftVerificationReport:
    draft_id: str
    passed: bool
    starter_fails_verify: bool
    reference_passes_verify: bool
    reference_passes_user_tests: bool
    starter_result: TestRunResult
    reference_verify_result: TestRunResult
    reference_user_result: TestRunResult


class AuthorService:
    """Manages local problem authoring drafts and publishing into QBank."""

    def __init__(
        self,
        *,
        paths: NeedCodePaths | None = None,
        config_store: ConfigStore | None = None,
        runner: PokeyRunner | None = None,
    ) -> None:
        self.paths = paths or get_paths()
        self.paths.ensure_dirs()
        self.config_store = config_store or ConfigStore(self.paths)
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

    def draft_dir_for(self, draft_id: str) -> Path:
        return self.paths.drafts_dir / _slugify(draft_id)

    def list_drafts(self) -> list[tuple[ProblemSpec, bool]]:
        """Return `(ProblemSpec, verified_ok)` for all drafts."""
        out: list[tuple[ProblemSpec, bool]] = []
        if not self.paths.drafts_dir.is_dir():
            return out
        for child in sorted(self.paths.drafts_dir.iterdir()):
            if child.is_dir() and (child / "problem.yaml").is_file():
                spec = load_problem_from_dir(child, source="draft")
                verified = self.is_verified(spec.id)
                out.append((spec, verified))
        return out

    def get_draft(self, draft_id: str) -> ProblemSpec:
        ddir = self.draft_dir_for(draft_id)
        if not (ddir / "problem.yaml").is_file():
            raise AuthoringError(
                f"Author draft {draft_id!r} not found in {self.paths.drafts_dir}."
            )
        return load_problem_from_dir(ddir, source="draft")

    def is_verified(self, draft_id: str) -> bool:
        marker = self.draft_dir_for(draft_id) / ".verification.json"
        if not marker.is_file():
            return False
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            return bool(data.get("passed"))
        except (OSError, json.JSONDecodeError):
            return False

    def create_manual_draft(
        self,
        problem_id: str,
        *,
        language: str = "python",
        title: str | None = None,
        difficulty: str = "easy",
        estimated_minutes: int = 20,
        parent_id: str | None = None,
        force: bool = False,
    ) -> ProblemSpec:
        """Scaffold a ready-to-edit problem draft from built-in Python or C++ template."""
        slug = _slugify(problem_id)
        lang = language.strip().lower()
        if lang not in {"python", "cpp"}:
            raise AuthoringError("Manual templates currently support `python` and `cpp`.")

        ddir = self.draft_dir_for(slug)
        if ddir.exists():
            if not force:
                raise AuthoringError(
                    f"Draft {slug!r} already exists at {ddir}. Pass --force to overwrite."
                )
            shutil.rmtree(ddir)

        base_img = self.config.docker.default_base_image_for(lang)
        display_title = title or slug.replace("-", " ").title()

        if lang == "python":
            spec = ProblemSpec(
                id=slug,
                title=display_title,
                language="python",
                difficulty=Difficulty(difficulty.lower()),
                estimated_minutes=estimated_minutes,
                tags=["practice"],
                summary=f"Implement {display_title} in Python.",
                parent_id=parent_id,
                solution_files=["solution.py"],
                user_test_files=["test_user.py"],
                env=ProblemEnv(base_image=base_img, apt=[], pip=[]),
                commands=ProblemCommands(
                    build="",
                    user_test="python3 -m unittest test_user.py -v",
                    verify_test="python3 -m unittest test_verify.py -v",
                ),
            )
            starter = {
                "solution.py": (
                    '"""Starter implementation."""\n\n'
                    "def solve(x: int) -> int:\n"
                    '    raise NotImplementedError("Implement solve()")\n'
                )
            }
            user_tests = {
                "test_user.py": (
                    "import unittest\n"
                    "from solution import solve\n\n"
                    "class TestUser(unittest.TestCase):\n"
                    "    def test_example(self) -> None:\n"
                    "        self.assertEqual(solve(2), 4)\n\n"
                    'if __name__ == "__main__":\n'
                    "    unittest.main()\n"
                )
            }
            verify_tests = {
                "test_verify.py": (
                    "import unittest\n"
                    "from solution import solve\n\n"
                    "class TestVerify(unittest.TestCase):\n"
                    "    def test_basic(self) -> None:\n"
                    "        self.assertEqual(solve(2), 4)\n"
                    "        self.assertEqual(solve(0), 0)\n"
                    "        self.assertEqual(solve(-3), -6)\n\n"
                    'if __name__ == "__main__":\n'
                    "    unittest.main()\n"
                )
            }
            reference = {
                "solution.py": (
                    '"""Reference implementation."""\n\n'
                    "def solve(x: int) -> int:\n"
                    "    return x * 2\n"
                )
            }
        else:
            cmake_project = re.sub(r"[^a-zA-Z0-9_]+", "_", slug)
            if not cmake_project or cmake_project[0].isdigit():
                cmake_project = f"nc_{cmake_project}"
            spec = ProblemSpec(
                id=slug,
                title=display_title,
                language="cpp",
                difficulty=Difficulty(difficulty.lower()),
                estimated_minutes=estimated_minutes,
                tags=["practice"],
                summary=f"Implement {display_title} in C++17 (CMake + GoogleTest).",
                parent_id=parent_id,
                solution_files=["solution.hpp"],
                user_test_files=["test_user.cpp"],
                build_files=["CMakeLists.txt"],
                env=ProblemEnv(base_image=base_img, apt=[], pip=[]),
                commands=ProblemCommands(
                    build="",
                    user_test=(
                        "rm -rf /tmp/nc_build_user && "
                        "cmake -S . -B /tmp/nc_build_user -DCMAKE_BUILD_TYPE=Release && "
                        "cmake --build /tmp/nc_build_user --target user_tests && "
                        "/tmp/nc_build_user/user_tests"
                    ),
                    verify_test=(
                        "rm -rf /tmp/nc_build_verify && "
                        "cmake -S . -B /tmp/nc_build_verify -DCMAKE_BUILD_TYPE=Release && "
                        "cmake --build /tmp/nc_build_verify --target verify_tests && "
                        "/tmp/nc_build_verify/verify_tests"
                    ),
                ),
            )
            starter = {
                "CMakeLists.txt": (
                    "cmake_minimum_required(VERSION 3.16)\n"
                    f"project({cmake_project} LANGUAGES CXX)\n\n"
                    "set(CMAKE_CXX_STANDARD 17)\n"
                    "set(CMAKE_CXX_STANDARD_REQUIRED ON)\n"
                    "set(CMAKE_CXX_EXTENSIONS OFF)\n"
                    "set(CMAKE_EXPORT_COMPILE_COMMANDS ON)\n\n"
                    "find_package(GTest REQUIRED)\n"
                    "enable_testing()\n\n"
                    'if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_user.cpp")\n'
                    "    add_executable(user_tests test_user.cpp)\n"
                    "    target_compile_options(user_tests PRIVATE -Wall -Wextra)\n"
                    "    target_link_libraries(user_tests PRIVATE GTest::gtest_main)\n"
                    "    add_test(NAME user_tests COMMAND user_tests)\n"
                    "endif()\n\n"
                    'if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_verify.cpp")\n'
                    "    add_executable(verify_tests test_verify.cpp)\n"
                    "    target_compile_options(verify_tests PRIVATE -Wall -Wextra)\n"
                    "    target_link_libraries(verify_tests PRIVATE GTest::gtest_main)\n"
                    "    add_test(NAME verify_tests COMMAND verify_tests)\n"
                    "endif()\n"
                ),
                "solution.hpp": (
                    "#pragma once\n\n"
                    "inline int solve(int x) {\n"
                    "    // TODO: implement\n"
                    "    (void)x;\n"
                    "    return 0;\n"
                    "}\n"
                ),
            }
            user_tests = {
                "test_user.cpp": (
                    "#include <gtest/gtest.h>\n"
                    '#include "solution.hpp"\n\n'
                    "TEST(UserTests, Example) {\n"
                    "    EXPECT_EQ(solve(2), 4);\n"
                    "}\n"
                )
            }
            verify_tests = {
                "test_verify.cpp": (
                    "#include <gtest/gtest.h>\n"
                    '#include "solution.hpp"\n\n'
                    "TEST(VerifyTests, BasicCases) {\n"
                    "    EXPECT_EQ(solve(2), 4);\n"
                    "    EXPECT_EQ(solve(0), 0);\n"
                    "    EXPECT_EQ(solve(-3), -6);\n"
                    "}\n"
                )
            }
            reference = {
                "solution.hpp": (
                    "#pragma once\n\n"
                    "inline int solve(int x) {\n"
                    "    return x * 2;\n"
                    "}\n"
                )
            }

        manual_build_note = ""
        if lang == "cpp":
            manual_build_note = (
                "\n## Manual Build & Test (Inside Container)\n\n"
                "```bash\n"
                "cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure\n"
                "```\n"
            )

        statement = (
            f"# {display_title}\n\n"
            "## Problem Description\n\n"
            "Describe the problem, input/output contract, and edge cases here.\n\n"
            "## Unit Test Expectations\n\n"
            "Write your own tests in the user test file covering normal and edge cases.\n"
            f"{manual_build_note}"
        )
        hints = {
            "level1": "Think about the simplest invariant connecting input to output.",
            "level2": "Check edge cases such as 0 and negative numbers.",
            "level3": "Review your implementation and write unit tests for boundary values.",
        }

        self._write_draft_dir(
            ddir,
            spec=spec,
            statement_md=statement,
            starter_files=starter,
            user_test_files=user_tests,
            verify_test_files=verify_tests,
            reference_files=reference,
            hints=hints,
        )
        return load_problem_from_dir(ddir, source="draft")

    def _write_draft_dir(
        self,
        ddir: Path,
        *,
        spec: ProblemSpec,
        statement_md: str,
        starter_files: dict[str, str],
        user_test_files: dict[str, str],
        verify_test_files: dict[str, str],
        reference_files: dict[str, str],
        hints: dict[str, str],
    ) -> None:
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / "problem.yaml").write_text(
            yaml.safe_dump(spec.to_dict(), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        (ddir / "statement.md").write_text(statement_md, encoding="utf-8")
        (ddir / "hints.yaml").write_text(
            yaml.safe_dump(hints, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        for sub in ("starter", "user_tests", "verify_tests", "reference"):
            target = ddir / sub
            if target.exists():
                shutil.rmtree(target)
        _write_files_map(ddir / "starter", starter_files)
        _write_files_map(ddir / "user_tests", user_test_files)
        _write_files_map(ddir / "verify_tests", verify_test_files)
        _write_files_map(ddir / "reference", reference_files)

        marker = ddir / ".verification.json"
        if marker.exists():
            marker.unlink()

    def _payload_to_draft(self, payload: dict[str, Any], *, overwrite: bool = False) -> ProblemSpec:
        if not payload.get("id"):
            raise AuthoringError("AI draft JSON is missing required field `id`.")
        slug = _slugify(str(payload["id"]))
        ddir = self.draft_dir_for(slug)
        if ddir.exists() and not overwrite:
            raise AuthoringError(
                f"Draft {slug!r} already exists at {ddir}. Pass --force or refine it directly."
            )

        starter_map = {str(k): str(v) for k, v in (payload.get("starter_files") or {}).items()}
        build_files = [str(f) for f in (payload.get("build_files") or [])]
        if not build_files and "CMakeLists.txt" in starter_map:
            build_files = ["CMakeLists.txt"]
        solution_files = [
            str(f)
            for f in (
                payload.get("solution_files")
                or [k for k in starter_map.keys() if k not in build_files]
            )
            if str(f) not in build_files
        ]

        spec_dict = {
            "id": slug,
            "title": payload.get("title") or slug,
            "type": "standard",
            "difficulty": payload.get("difficulty") or "medium",
            "estimated_minutes": payload.get("estimated_minutes") or 30,
            "language": payload.get("language") or "python",
            "tags": payload.get("tags") or [],
            "summary": payload.get("summary") or "",
            "parent_id": payload.get("parent_id"),
            "solution_files": solution_files,
            "user_test_files": payload.get("user_test_files") or list((payload.get("user_test_files_content") or {}).keys()),
            "build_files": build_files,
            "env": payload.get("env") or {"base_image": self.config.docker.default_base_image_for(str(payload.get("language") or "python"))},
            "commands": payload.get("commands") or {},
        }
        spec = ProblemSpec.from_dict(spec_dict, source="draft", root_dir=ddir)
        hints_raw = payload.get("hints") or {}
        hints = {str(k): str(v) for k, v in hints_raw.items()} if isinstance(hints_raw, dict) else {}

        self._write_draft_dir(
            ddir,
            spec=spec,
            statement_md=str(payload.get("statement_md") or f"# {spec.title}\n"),
            starter_files={str(k): str(v) for k, v in (payload.get("starter_files") or {}).items()},
            user_test_files={str(k): str(v) for k, v in (payload.get("user_test_files_content") or {}).items()},
            verify_test_files={str(k): str(v) for k, v in (payload.get("verify_test_files_content") or {}).items()},
            reference_files={str(k): str(v) for k, v in (payload.get("reference_files") or {}).items()},
            hints=hints,
        )
        return load_problem_from_dir(ddir, source="draft")

    def draft_to_payload(self, draft_id: str) -> dict[str, Any]:
        spec = self.get_draft(draft_id)
        assert spec.root_dir is not None
        ddir = spec.root_dir
        hints = {}
        if (ddir / "hints.yaml").is_file():
            hints = yaml.safe_load((ddir / "hints.yaml").read_text(encoding="utf-8")) or {}
        payload = spec.to_dict()
        payload.update(
            {
                "statement_md": (ddir / "statement.md").read_text(encoding="utf-8")
                if (ddir / "statement.md").is_file()
                else "",
                "starter_files": _read_dir_files(ddir / "starter"),
                "user_test_files_content": _read_dir_files(ddir / "user_tests"),
                "verify_test_files_content": _read_dir_files(ddir / "verify_tests"),
                "reference_files": _read_dir_files(ddir / "reference"),
                "hints": hints,
            }
        )
        return payload

    def generate_draft(
        self,
        requirement: str,
        *,
        language: str = "python",
        difficulty: str = "medium",
        estimated_minutes: int = 30,
        parent_id: str | None = None,
        force: bool = False,
    ) -> ProblemSpec:
        """Generate a complete problem draft via configured AI API."""
        parent = self.bank.get_problem(parent_id) if parent_id else None
        messages = build_generate_messages(
            requirement,
            language=language,
            difficulty=difficulty,
            estimated_minutes=estimated_minutes,
            parent_problem=parent,
            base_image=self.config.docker.default_base_image_for(language),
        )
        client = AIClient(self.config.ai)
        raw = client.chat(messages, model=self.config.ai.effective_author_model)
        payload = extract_json_object(raw)
        if parent_id and not payload.get("parent_id"):
            payload["parent_id"] = parent_id
        return self._payload_to_draft(payload, overwrite=force)

    def refine_draft(self, draft_id: str, instruction: str) -> ProblemSpec:
        """Ask AI to revise an existing draft according to user evaluation feedback."""
        current = self.draft_to_payload(draft_id)
        messages = build_refine_messages(current, instruction)
        client = AIClient(self.config.ai)
        raw = client.chat(messages, model=self.config.ai.effective_author_model)
        updated = extract_json_object(raw)
        updated["id"] = current["id"]  # keep draft slug stable
        return self._payload_to_draft(updated, overwrite=True)

    def verify_draft(self, draft_id: str) -> DraftVerificationReport:
        """Validate draft inside an ephemeral pokeymans container:
        1. starter + verify_tests MUST FAIL
        2. reference + verify_tests MUST PASS
        3. reference + user_tests MUST PASS
        """
        spec = self.get_draft(draft_id)
        assert spec.root_dir is not None
        if not spec.starter_dir or not spec.starter_dir.is_dir():
            raise AuthoringError(f"Draft {draft_id!r} is missing starter/ directory.")
        if not spec.verify_tests_dir or not spec.verify_tests_dir.is_dir():
            raise AuthoringError(f"Draft {draft_id!r} is missing verify_tests/ directory.")
        if not spec.reference_dir or not spec.reference_dir.is_dir():
            raise AuthoringError(f"Draft {draft_id!r} is missing reference/ directory.")
        if not spec.user_tests_dir or not spec.user_tests_dir.is_dir():
            raise AuthoringError(f"Draft {draft_id!r} is missing user_tests/ directory.")

        pod_name = f"nc-verify-{_slugify(spec.id)[:20]}"
        with tempfile.TemporaryDirectory(prefix="needcode_author_verify_") as tmp:
            tmp_ws = Path(tmp)
            container_name = self.runner.ensure_up(spec, tmp_ws, pod_name=pod_name, recreate=True)
            try:
                starter_res = self.runner.run_author_pair(
                    spec,
                    code_dir=spec.starter_dir,
                    tests_dir=spec.verify_tests_dir,
                    test_command=spec.commands.verify_test,
                    container_name=container_name,
                    kind="author_starter_verify",
                )
                ref_verify_res = self.runner.run_author_pair(
                    spec,
                    code_dir=spec.reference_dir,
                    tests_dir=spec.verify_tests_dir,
                    test_command=spec.commands.verify_test,
                    container_name=container_name,
                    kind="author_ref_verify",
                )
                ref_user_res = self.runner.run_author_pair(
                    spec,
                    code_dir=spec.reference_dir,
                    tests_dir=spec.user_tests_dir,
                    test_command=spec.commands.user_test,
                    container_name=container_name,
                    kind="author_ref_user",
                )
            finally:
                self.runner.stop(tmp_ws)

        starter_fails = not starter_res.passed
        ref_verify_passes = ref_verify_res.passed
        ref_user_passes = ref_user_res.passed
        overall = starter_fails and ref_verify_passes and ref_user_passes

        marker_payload = {
            "draft_id": spec.id,
            "verified_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "passed": overall,
            "starter_fails_verify": starter_fails,
            "reference_passes_verify": ref_verify_passes,
            "reference_passes_user_tests": ref_user_passes,
        }
        (spec.root_dir / ".verification.json").write_text(
            json.dumps(marker_payload, indent=2) + "\n", encoding="utf-8"
        )

        return DraftVerificationReport(
            draft_id=spec.id,
            passed=overall,
            starter_fails_verify=starter_fails,
            reference_passes_verify=ref_verify_passes,
            reference_passes_user_tests=ref_user_passes,
            starter_result=starter_res,
            reference_verify_result=ref_verify_res,
            reference_user_result=ref_user_res,
        )

    def publish_draft(
        self,
        draft_id: str,
        *,
        git_repo_dir: Path | None = None,
        branch: str = "QBank",
        push: bool = False,
        skip_verify_check: bool = False,
    ) -> tuple[Path, str]:
        """Publish a verified draft to local personal QBank or a git QBank checkout."""
        spec = self.get_draft(draft_id)
        assert spec.root_dir is not None

        if not skip_verify_check and not self.is_verified(spec.id):
            raise AuthoringError(
                f"Draft {spec.id!r} has not passed verification yet. "
                f"Run `needcode author verify {spec.id}` first (or pass --skip-verify)."
            )

        if git_repo_dir is not None:
            return publish_problem_to_git_repo(
                spec.root_dir,
                git_repo_dir.expanduser().resolve(),
                branch=branch,
                push=push,
            )

        dest = publish_problem_to_dir(
            spec.root_dir,
            self.paths.local_qbank_dir,
            branch="local",
            overwrite=True,
        )
        return dest, ""

    def delete_draft(self, draft_id: str) -> Path:
        """Delete a local authoring draft directory."""
        ddir = self.draft_dir_for(draft_id)
        if not ddir.is_dir():
            raise AuthoringError(
                f"Author draft {draft_id!r} not found in {self.paths.drafts_dir}."
            )
        shutil.rmtree(ddir)
        return ddir
