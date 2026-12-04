"""Domain-specific exception hierarchy for NeedCode."""

from __future__ import annotations


class NeedCodeError(Exception):
    """Base error for all NeedCode operations."""


class ConfigError(NeedCodeError):
    """Configuration file or value error."""


class QBankError(NeedCodeError):
    """Problem bank synchronization, parsing, or lookup error."""


class ProblemNotFoundError(QBankError):
    """Requested problem ID could not be located in any configured bank."""


class WorkspaceError(NeedCodeError):
    """Problem workspace setup or state error."""


class RuntimeExecutionError(NeedCodeError):
    """Docker / pokeymans container provisioning or command execution error."""


class AIError(NeedCodeError):
    """AI API configuration, transport, or response parsing error."""


class AuthoringError(NeedCodeError):
    """Problem draft authoring, verification, or publishing error."""
