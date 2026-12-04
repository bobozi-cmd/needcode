"""Practice state, test execution, and submission dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class PracticeStatus(str, Enum):
    TODO = "todo"
    DRAFT = "draft"
    SOLVED = "solved"


@dataclass
class TestRunResult:
    kind: str  # "user_test" | "check_ut" | "verify_test"
    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout.rstrip())
        if self.stderr.strip():
            parts.append(self.stderr.rstrip())
        return "\n".join(parts)


@dataclass
class DraftState:
    problem_id: str
    source: str
    workspace_dir: Path
    status: PracticeStatus
    started_at: str
    updated_at: str
    elapsed_seconds: int = 0
    attempt_number: int = 1
    container_name: str = ""


@dataclass
class SubmissionRecord:
    id: int
    problem_id: str
    source: str
    attempt_number: int
    created_at: str
    elapsed_seconds: int
    user_test_passed: bool
    verify_test_passed: bool
    overall_passed: bool
    user_test_output: str
    verify_test_output: str
    snapshot_dir: Path
    notes: str = ""
    files: list[str] = field(default_factory=list)
