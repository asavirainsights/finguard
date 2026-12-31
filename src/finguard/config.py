"""Configuration: one YAML file plus environment-variable overrides."""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "finguard.yaml"
SQL_DIR = PROJECT_ROOT / "sql"


def _apply_env(values: dict[str, Any], environ: dict[str, str]) -> None:
    for name, raw in environ.items():
        if not name.startswith("FINGUARD__"):
            continue
        path = name.lower().split("__")[1:]
        node = values
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = yaml.safe_load(raw)


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


@dataclass
class Settings:
    values: dict[str, Any] = field(default_factory=dict)

    def __getitem__(self, section: str) -> Any:
        return self.values[section]

    @property
    def data_dir(self) -> Path:
        root = Path(self.values["storage"]["root"])
        return root if root.is_absolute() else PROJECT_ROOT / root

    @property
    def raw_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "raw"

    @property
    def landing_dir(self) -> Path:
        return self.data_dir / "landing"

    @property
    def lake_uri(self) -> str:
        root = str(self.values["storage"]["root"])
        return root.rstrip("/") + "/lake" if "://" in root else (self.data_dir / "lake").as_posix()

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse" / "finguard.duckdb"

    @property
    def ops_path(self) -> Path:
        return self.data_dir / "ops" / "operations.sqlite"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def table_uri(self, layer: str, table: str) -> str:
        return f"{self.lake_uri}/{layer}/{table}"

    def with_overrides(self, **sections: Any) -> Settings:
        return Settings(_merge(copy.deepcopy(self.values), sections))


def load_settings(path: Path | str | None = None, **overrides: Any) -> Settings:
    values = yaml.safe_load(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8"))
    _apply_env(values, dict(os.environ))
    return Settings(_merge(values, overrides))
