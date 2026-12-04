"""YAML-backed configuration store for NeedCode."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from needcode.exceptions import ConfigError
from needcode.models.config import AppConfig, CoachMode, QBankSource
from needcode.paths import NeedCodePaths, get_paths


def _parse_scalar(raw: str, current: Any) -> Any:
    if isinstance(current, bool):
        lowered = raw.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
        raise ConfigError(f"Expected boolean value, got {raw!r}.")
    if isinstance(current, int) and not isinstance(current, bool):
        try:
            return int(raw)
        except ValueError as exc:
            raise ConfigError(f"Expected integer value, got {raw!r}.") from exc
    if isinstance(current, float):
        try:
            return float(raw)
        except ValueError as exc:
            raise ConfigError(f"Expected float value, got {raw!r}.") from exc
    return raw


class ConfigStore:
    """Loads, saves, and updates `~/.config/needcode/config.yaml`."""

    def __init__(self, paths: NeedCodePaths | None = None) -> None:
        self.paths = paths or get_paths()

    @property
    def path(self) -> Path:
        return self.paths.config_file

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> AppConfig:
        if not self.path.is_file():
            return AppConfig()
        try:
            raw = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigError(f"Failed to read config {self.path}: {exc}") from exc
        if raw is None:
            return AppConfig()
        if not isinstance(raw, dict):
            raise ConfigError(f"Malformed config file {self.path}: expected YAML mapping.")
        return AppConfig.from_dict(raw)

    def save(self, config: AppConfig) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(
            config.to_dict(),
            sort_keys=False,
            allow_unicode=True,
        )
        self.path.write_text(dumped, encoding="utf-8")
        return self.path

    def init(self, *, force: bool = False) -> Path:
        if self.path.is_file() and not force:
            return self.path
        return self.save(AppConfig())

    def set_value(self, dotted_key: str, raw_value: str) -> AppConfig:
        """Update a scalar setting using dotted notation like `ai.base_url`."""
        cfg = self.load()
        data = cfg.to_dict()
        parts = [p.strip() for p in dotted_key.split(".") if p.strip()]
        if not parts:
            raise ConfigError("Config key cannot be empty.")

        target: Any = data
        for part in parts[:-1]:
            if not isinstance(target, dict) or part not in target:
                raise ConfigError(f"Unknown configuration key: {dotted_key!r}")
            target = target[part]

        leaf = parts[-1]
        if not isinstance(target, dict) or leaf not in target:
            raise ConfigError(f"Unknown configuration key: {dotted_key!r}")

        current = target[leaf]
        if isinstance(current, (dict, list)):
            raise ConfigError(
                f"Cannot set complex field {dotted_key!r} directly; use dedicated subcommands."
            )

        if dotted_key == "agent.coach_mode":
            try:
                CoachMode(raw_value.strip().lower())
            except ValueError as exc:
                valid = ", ".join(m.value for m in CoachMode)
                raise ConfigError(f"Invalid coach_mode {raw_value!r}. Valid: {valid}") from exc
            target[leaf] = raw_value.strip().lower()
        else:
            target[leaf] = _parse_scalar(raw_value, current)

        updated = AppConfig.from_dict(data)
        self.save(updated)
        return updated

    def add_qbank_source(self, name: str, url: str, branch: str = "QBank") -> AppConfig:
        cfg = self.load()
        cleaned = name.strip()
        if not cleaned or cleaned == "local":
            raise ConfigError("Source name must be non-empty and cannot be reserved name 'local'.")
        for existing in cfg.qbank_sources:
            if existing.name == cleaned:
                existing.url = url.strip()
                existing.branch = branch.strip() or "QBank"
                existing.enabled = True
                self.save(cfg)
                return cfg
        cfg.qbank_sources.append(
            QBankSource(name=cleaned, url=url.strip(), branch=branch.strip() or "QBank")
        )
        self.save(cfg)
        return cfg

    def remove_qbank_source(self, name: str) -> AppConfig:
        cfg = self.load()
        before = len(cfg.qbank_sources)
        cfg.qbank_sources = [s for s in cfg.qbank_sources if s.name != name]
        if len(cfg.qbank_sources) == before:
            raise ConfigError(f"QBank source {name!r} not found.")
        self.save(cfg)
        return cfg

    def resolve_workspace_root(self, config: AppConfig | None = None) -> Path:
        cfg = config or self.load()
        if cfg.workspace_root:
            return Path(cfg.workspace_root).expanduser().resolve()
        return self.paths.default_workspaces_dir
