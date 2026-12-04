"""Centralized filesystem paths for NeedCode (XDG-compliant, NEEDCODE_HOME overridable)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class NeedCodePaths:
    config_dir: Path
    cache_dir: Path
    data_dir: Path
    state_dir: Path

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.yaml"

    @property
    def qbanks_cache_dir(self) -> Path:
        return self.cache_dir / "qbanks"

    @property
    def local_qbank_dir(self) -> Path:
        return self.data_dir / "local_qbank"

    @property
    def drafts_dir(self) -> Path:
        return self.data_dir / "drafts"

    @property
    def default_workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def db_file(self) -> Path:
        return self.state_dir / "needcode.db"

    @property
    def submissions_dir(self) -> Path:
        return self.state_dir / "submissions"

    def ensure_dirs(self) -> None:
        for path in (
            self.config_dir,
            self.qbanks_cache_dir,
            self.local_qbank_dir,
            self.drafts_dir,
            self.default_workspaces_dir,
            self.state_dir,
            self.submissions_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def get_paths(home_override: Path | None = None) -> NeedCodePaths:
    """Resolve NeedCode directories.

    If `home_override` or `$NEEDCODE_HOME` is set, all directories live under that root
    for clean isolation in tests or portable setups.
    """
    env_home = os.environ.get("NEEDCODE_HOME")
    if home_override is not None:
        base = Path(home_override).expanduser().resolve()
        return NeedCodePaths(
            config_dir=base / "config",
            cache_dir=base / "cache",
            data_dir=base / "data",
            state_dir=base / "state",
        )
    if env_home:
        base = Path(env_home).expanduser().resolve()
        return NeedCodePaths(
            config_dir=base / "config",
            cache_dir=base / "cache",
            data_dir=base / "data",
            state_dir=base / "state",
        )

    home = Path.home()
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    xdg_cache = Path(os.environ.get("XDG_CACHE_HOME", home / ".cache"))
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    xdg_state = Path(os.environ.get("XDG_STATE_HOME", home / ".local" / "state"))
    return NeedCodePaths(
        config_dir=xdg_config / "needcode",
        cache_dir=xdg_cache / "needcode",
        data_dir=xdg_data / "needcode",
        state_dir=xdg_state / "needcode",
    )
