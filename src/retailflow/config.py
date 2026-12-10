"""Typed pipeline configuration.

Config resolution order (later wins):
  1. Built-in defaults in this module
  2. config/pipeline.toml (path overridable via RETAILFLOW_CONFIG env var)
  3. Environment variables prefixed with RETAILFLOW_ (e.g. RETAILFLOW_DATA_DIR)

No secrets live in config files; cloud credentials are read from standard
environment variables by the Azure adapters only when those paths are used.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Filesystem layout and behavioural switches for the local pipeline."""

    data_dir: Path = REPO_ROOT / "data"
    bronze_dir: Path | None = None
    silver_dir: Path | None = None
    gold_dir: Path | None = None
    quarantine_dir: Path | None = None
    manifest_path: Path | None = None
    sqlite_path: Path | None = None
    log_level: str = "INFO"
    # Special stock codes excluded from product-level analytics (kept in facts).
    special_stock_codes: tuple[str, ...] = ("POST", "C2", "M", "D", "B")

    def __post_init__(self) -> None:
        base = Path(self.data_dir)
        if not base.is_absolute():  # relative config paths resolve against repo root
            base = REPO_ROOT / base
        object.__setattr__(self, "data_dir", base)
        for attr, sub in (
            ("bronze_dir", "bronze"),
            ("silver_dir", "silver/valid"),
            ("gold_dir", "gold"),
            ("quarantine_dir", "silver/quarantine"),
            ("manifest_path", "_manifest/batches.jsonl"),
            ("sqlite_path", "analytics/retailflow.db"),
        ):
            if getattr(self, attr) is None:
                object.__setattr__(self, attr, base / sub)

    def ensure_dirs(self) -> None:
        for p in (
            self.bronze_dir,
            self.silver_dir,
            self.gold_dir,
            self.quarantine_dir,
            self.manifest_path.parent,
            self.sqlite_path.parent,
        ):
            Path(p).mkdir(parents=True, exist_ok=True)


def _load_toml(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        import tomllib

        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
        return raw.get("pipeline", {})
    except Exception:  # malformed config must fail loudly at use time, not silently
        raise ValueError(f"Could not parse config file: {path}")


def load_settings(config_path: str | os.PathLike | None = None) -> Settings:
    """Build Settings from defaults, TOML file, then environment overrides."""
    cfg_file = (
        Path(config_path)
        if config_path
        else Path(os.environ.get("RETAILFLOW_CONFIG", REPO_ROOT / "config" / "pipeline.toml"))
    )
    kwargs: dict = dict(_load_toml(cfg_file))
    for f in fields(Settings):
        env_key = f"RETAILFLOW_{f.name.upper()}"
        if env_key in os.environ:
            kwargs[f.name] = os.environ[env_key]
    if "special_stock_codes" in kwargs and isinstance(kwargs["special_stock_codes"], str):
        kwargs["special_stock_codes"] = tuple(
            s.strip().upper() for s in kwargs["special_stock_codes"].split(",") if s.strip()
        )
    if "data_dir" in kwargs:
        kwargs["data_dir"] = Path(kwargs["data_dir"])
    return Settings(**kwargs)
