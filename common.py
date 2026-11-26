"""Shared helpers: config loading and path resolution."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


def load_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def resolve(p: str | Path) -> Path:
    """Paths in config.yaml are relative to the project root."""
    p = Path(p)
    return p if p.is_absolute() else ROOT / p
