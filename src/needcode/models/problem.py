"""Problem definition and catalog dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class ProblemType(str, Enum):
    STANDARD = "standard"
    PERFORMANCE = "performance"  # Reserved for future profiling/benchmark problems


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


@dataclass
class ProblemEnv:
    base_image: str = "python"
    apt: list[str] = field(default_factory=list)
    pip: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    gpus: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_image": self.base_image,
            "apt": list(self.apt),
            "pip": list(self.pip),
            "env": dict(self.env),
            "gpus": self.gpus,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProblemEnv:
        return cls(
            base_image=str(data.get("base_image") or "python"),
            apt=[str(x) for x in (data.get("apt") or [])],
            pip=[str(x) for x in (data.get("pip") or [])],
            env={str(k): str(v) for k, v in (data.get("env") or {}).items()},
            gpus=str(data["gpus"]) if data.get("gpus") else None,
        )


@dataclass
class ProblemCommands:
    build: str = ""
    user_test: str = ""
    verify_test: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "build": self.build,
            "user_test": self.user_test,
            "verify_test": self.verify_test,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProblemCommands:
        return cls(
            build=str(data.get("build") or ""),
            user_test=str(data.get("user_test") or ""),
            verify_test=str(data.get("verify_test") or ""),
        )


@dataclass
class ProblemSpec:
    id: str
    title: str
    language: str
    difficulty: Difficulty = Difficulty.EASY
    estimated_minutes: int = 20
    type: ProblemType = ProblemType.STANDARD
    tags: list[str] = field(default_factory=list)
    summary: str = ""
    parent_id: str | None = None
    solution_files: list[str] = field(default_factory=list)
    user_test_files: list[str] = field(default_factory=list)
    build_files: list[str] = field(default_factory=list)
    env: ProblemEnv = field(default_factory=ProblemEnv)
    commands: ProblemCommands = field(default_factory=ProblemCommands)
    # Runtime-populated fields (not serialized in problem.yaml)
    source: str = "local"
    root_dir: Path | None = None

    @property
    def statement_path(self) -> Path | None:
        return (self.root_dir / "statement.md") if self.root_dir else None

    @property
    def starter_dir(self) -> Path | None:
        return (self.root_dir / "starter") if self.root_dir else None

    @property
    def user_tests_dir(self) -> Path | None:
        return (self.root_dir / "user_tests") if self.root_dir else None

    @property
    def verify_tests_dir(self) -> Path | None:
        return (self.root_dir / "verify_tests") if self.root_dir else None

    @property
    def reference_dir(self) -> Path | None:
        return (self.root_dir / "reference") if self.root_dir else None

    @property
    def hints_path(self) -> Path | None:
        return (self.root_dir / "hints.yaml") if self.root_dir else None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "type": self.type.value,
            "difficulty": self.difficulty.value,
            "estimated_minutes": self.estimated_minutes,
            "language": self.language,
            "tags": list(self.tags),
            "summary": self.summary,
            "parent_id": self.parent_id,
            "solution_files": list(self.solution_files),
            "user_test_files": list(self.user_test_files),
            "env": self.env.to_dict(),
            "commands": self.commands.to_dict(),
        }
        if self.build_files:
            payload["build_files"] = list(self.build_files)
        return payload

    def to_catalog_entry(self, rel_path: str) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "type": self.type.value,
            "difficulty": self.difficulty.value,
            "estimated_minutes": self.estimated_minutes,
            "language": self.language,
            "tags": list(self.tags),
            "summary": self.summary,
            "parent_id": self.parent_id,
            "path": rel_path,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        source: str = "local",
        root_dir: Path | None = None,
    ) -> ProblemSpec:
        raw_diff = str(data.get("difficulty") or Difficulty.EASY.value).lower()
        try:
            difficulty = Difficulty(raw_diff)
        except ValueError:
            difficulty = Difficulty.EASY

        raw_type = str(data.get("type") or ProblemType.STANDARD.value).lower()
        try:
            ptype = ProblemType(raw_type)
        except ValueError:
            ptype = ProblemType.STANDARD

        return cls(
            id=str(data["id"]),
            title=str(data.get("title") or data["id"]),
            language=str(data.get("language") or "python").lower(),
            difficulty=difficulty,
            estimated_minutes=int(data.get("estimated_minutes") or 20),
            type=ptype,
            tags=[str(t).strip().lower() for t in (data.get("tags") or []) if str(t).strip()],
            summary=str(data.get("summary") or ""),
            parent_id=str(data["parent_id"]) if data.get("parent_id") else None,
            solution_files=[str(f) for f in (data.get("solution_files") or [])],
            user_test_files=[str(f) for f in (data.get("user_test_files") or [])],
            build_files=[str(f) for f in (data.get("build_files") or [])],
            env=ProblemEnv.from_dict(data.get("env") or {}),
            commands=ProblemCommands.from_dict(data.get("commands") or {}),
            source=source,
            root_dir=root_dir,
        )


@dataclass
class ProblemCatalog:
    version: str = "1"
    branch: str = "QBank"
    problems: list[ProblemSpec] = field(default_factory=list)
