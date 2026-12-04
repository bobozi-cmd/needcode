"""Configuration dataclasses for NeedCode."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

DEFAULT_QBANK_REPO = "https://github.com/bobozi-cmd/needcode.git"
DEFAULT_QBANK_BRANCH = "QBank"
DEFAULT_CODE_ENV_REPO = DEFAULT_QBANK_REPO
DEFAULT_CODE_ENV_BRANCH = "code-env"
DEFAULT_BASE_IMAGE = "python"
DEFAULT_CPP_BASE_IMAGE = "cpp"
DEFAULT_CUDA_BASE_IMAGE = "cuda"


class CoachMode(str, Enum):
    STRICT = "strict"
    PAIR = "pair"
    POSTMORTEM = "postmortem"


@dataclass
class QBankSource:
    name: str
    url: str
    branch: str = DEFAULT_QBANK_BRANCH
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "branch": self.branch,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QBankSource:
        return cls(
            name=str(data["name"]),
            url=str(data["url"]),
            branch=str(data.get("branch") or DEFAULT_QBANK_BRANCH),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class DockerConfig:
    default_base_image: str = DEFAULT_BASE_IMAGE
    default_cpp_base_image: str = DEFAULT_CPP_BASE_IMAGE
    default_cuda_base_image: str = DEFAULT_CUDA_BASE_IMAGE
    force_base_image: str = ""
    base_images_repo: str = DEFAULT_CODE_ENV_REPO
    base_images_branch: str = DEFAULT_CODE_ENV_BRANCH
    apt_mirror: str = ""
    pip_index_url: str = ""
    bootstrap_timeout_seconds: int = 300
    command_timeout_seconds: int = 120
    generate_devcontainer: bool = True

    def default_base_image_for(self, language: str) -> str:
        lang = language.strip().lower()
        if lang in {"cpp", "c++", "cc", "cxx", "c"}:
            return self.default_cpp_base_image
        if lang in {"cuda", "cu", "triton"}:
            return self.default_cuda_base_image
        return self.default_base_image

    def to_dict(self) -> dict[str, Any]:
        return {
            "default_base_image": self.default_base_image,
            "default_cpp_base_image": self.default_cpp_base_image,
            "default_cuda_base_image": self.default_cuda_base_image,
            "force_base_image": self.force_base_image,
            "base_images_repo": self.base_images_repo,
            "base_images_branch": self.base_images_branch,
            "apt_mirror": self.apt_mirror,
            "pip_index_url": self.pip_index_url,
            "bootstrap_timeout_seconds": self.bootstrap_timeout_seconds,
            "command_timeout_seconds": self.command_timeout_seconds,
            "generate_devcontainer": self.generate_devcontainer,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DockerConfig:
        return cls(
            default_base_image=str(data.get("default_base_image") or DEFAULT_BASE_IMAGE),
            default_cpp_base_image=str(data.get("default_cpp_base_image") or DEFAULT_CPP_BASE_IMAGE),
            default_cuda_base_image=str(data.get("default_cuda_base_image") or DEFAULT_CUDA_BASE_IMAGE),
            force_base_image=str(data.get("force_base_image") or ""),
            base_images_repo=str(data.get("base_images_repo") or DEFAULT_CODE_ENV_REPO),
            base_images_branch=str(data.get("base_images_branch") or DEFAULT_CODE_ENV_BRANCH),
            apt_mirror=str(data.get("apt_mirror") or ""),
            pip_index_url=str(data.get("pip_index_url") or ""),
            bootstrap_timeout_seconds=int(data.get("bootstrap_timeout_seconds", 300)),
            command_timeout_seconds=int(data.get("command_timeout_seconds", 120)),
            generate_devcontainer=bool(data.get("generate_devcontainer", True)),
        )


@dataclass
class AIConfig:
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    author_model: str = ""
    temperature: float = 0.2
    timeout_seconds: int = 120

    @property
    def effective_author_model(self) -> str:
        return self.author_model or self.model

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "api_key": self.api_key,
            "model": self.model,
            "author_model": self.author_model,
            "temperature": self.temperature,
            "timeout_seconds": self.timeout_seconds,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AIConfig:
        return cls(
            base_url=str(data.get("base_url") or "https://api.openai.com/v1"),
            api_key=str(data.get("api_key") or ""),
            model=str(data.get("model") or "gpt-4o-mini"),
            author_model=str(data.get("author_model") or ""),
            temperature=float(data.get("temperature", 0.2)),
            timeout_seconds=int(data.get("timeout_seconds", 120)),
        )


@dataclass
class AgentConfig:
    coach_mode: CoachMode = CoachMode.STRICT
    sync_claude_md: bool = True
    extra_instructions: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "coach_mode": self.coach_mode.value,
            "sync_claude_md": self.sync_claude_md,
            "extra_instructions": self.extra_instructions,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentConfig:
        raw_mode = str(data.get("coach_mode") or CoachMode.STRICT.value).lower()
        try:
            mode = CoachMode(raw_mode)
        except ValueError:
            mode = CoachMode.STRICT
        return cls(
            coach_mode=mode,
            sync_claude_md=bool(data.get("sync_claude_md", True)),
            extra_instructions=str(data.get("extra_instructions") or ""),
        )


@dataclass
class AppConfig:
    version: str = "1"
    workspace_root: str = ""
    qbank_sources: list[QBankSource] = field(
        default_factory=lambda: [
            QBankSource(
                name="official",
                url=DEFAULT_QBANK_REPO,
                branch=DEFAULT_QBANK_BRANCH,
                enabled=True,
            )
        ]
    )
    docker: DockerConfig = field(default_factory=DockerConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "workspace_root": self.workspace_root,
            "qbank_sources": [s.to_dict() for s in self.qbank_sources],
            "docker": self.docker.to_dict(),
            "ai": self.ai.to_dict(),
            "agent": self.agent.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        raw_sources = data.get("qbank_sources")
        if isinstance(raw_sources, list):
            sources = [
                QBankSource.from_dict(item)
                for item in raw_sources
                if isinstance(item, dict) and item.get("name") and item.get("url")
            ]
        else:
            sources = [
                QBankSource(
                    name="official",
                    url=DEFAULT_QBANK_REPO,
                    branch=DEFAULT_QBANK_BRANCH,
                    enabled=True,
                )
            ]

        return cls(
            version=str(data.get("version") or "1"),
            workspace_root=str(data.get("workspace_root") or ""),
            qbank_sources=sources,
            docker=DockerConfig.from_dict(data.get("docker") or {}),
            ai=AIConfig.from_dict(data.get("ai") or {}),
            agent=AgentConfig.from_dict(data.get("agent") or {}),
        )
