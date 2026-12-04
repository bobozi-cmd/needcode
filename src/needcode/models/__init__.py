"""Domain models for NeedCode."""

from needcode.models.config import (
    DEFAULT_QBANK_BRANCH,
    DEFAULT_QBANK_REPO,
    AgentConfig,
    AIConfig,
    AppConfig,
    CoachMode,
    DockerConfig,
    QBankSource,
)
from needcode.models.practice import (
    DraftState,
    PracticeStatus,
    SubmissionRecord,
    TestRunResult,
)
from needcode.models.problem import (
    Difficulty,
    ProblemCatalog,
    ProblemCommands,
    ProblemEnv,
    ProblemSpec,
    ProblemType,
)

__all__ = [
    "AIConfig",
    "AgentConfig",
    "AppConfig",
    "CoachMode",
    "DEFAULT_QBANK_BRANCH",
    "DEFAULT_QBANK_REPO",
    "Difficulty",
    "DockerConfig",
    "DraftState",
    "PracticeStatus",
    "ProblemCatalog",
    "ProblemCommands",
    "ProblemEnv",
    "ProblemSpec",
    "ProblemType",
    "QBankSource",
    "SubmissionRecord",
    "TestRunResult",
]
