"""Platform-correct path resolution for VAS (issue #39).

No location is hardcoded. Resolution order for the database path:

1. ``--db`` flag (explicit)
2. ``VAS_DB`` environment variable
3. ``db`` key in the platform config file (``config.toml``)
4. Platform default data directory (XDG on Linux, Application Support on
   macOS, LOCALAPPDATA on Windows — via ``platformdirs``)

Config and data directories themselves come from ``platformdirs``
(``user_config_dir`` / ``user_data_dir``), which implement the XDG Base
Directory Specification on Linux and the platform conventions on macOS and
Windows.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir

APP_NAME = "vas"
CONFIG_FILENAME = "config.toml"


@dataclass(frozen=True)
class Paths:
    """Resolved platform paths for a VAS installation."""

    config_dir: Path
    data_dir: Path
    db_path: Path
    source: str  # "flag" | "env" | "config" | "default"


def config_dir() -> Path:
    """Platform config directory for VAS (never hardcoded)."""
    return Path(user_config_dir(APP_NAME))


def data_dir() -> Path:
    """Platform data directory for VAS (never hardcoded)."""
    return Path(user_data_dir(APP_NAME))


def load_config() -> dict:
    """Parse the platform config file (empty dict when absent/unreadable)."""
    config_path = config_dir() / CONFIG_FILENAME
    if not config_path.is_file():
        return {}
    try:
        with config_path.open("rb") as fh:
            return tomllib.load(fh)
    except (tomllib.TOMLDecodeError, OSError):
        return {}


def _config_db_path(config_path: Path) -> Path | None:
    """Read ``[vas] db`` from the config file, if present."""
    if not config_path.is_file():
        return None
    try:
        with config_path.open("rb") as fh:
            data = tomllib.load(fh)
    except (tomllib.TOMLDecodeError, OSError):
        return None
    value = data.get("vas", {}).get("db")
    return Path(value).expanduser() if value else None


def resolve(db_flag: str | None = None, environ: Mapping[str, str] | None = None) -> Paths:
    """Resolve config/data dirs and the database path.

    ``db_flag`` wins over ``VAS_DB``, which wins over the config file,
    which wins over the platform default.
    """
    env = os.environ if environ is None else environ
    cfg_dir = config_dir()
    dat_dir = data_dir()
    default_db = dat_dir / "vas.db"

    if db_flag:
        return Paths(cfg_dir, dat_dir, Path(db_flag).expanduser(), "flag")

    env_db = env.get("VAS_DB")
    if env_db:
        return Paths(cfg_dir, dat_dir, Path(env_db).expanduser(), "env")

    cfg_db = _config_db_path(cfg_dir / CONFIG_FILENAME)
    if cfg_db is not None:
        return Paths(cfg_dir, dat_dir, cfg_db, "config")

    return Paths(cfg_dir, dat_dir, default_db, "default")
