"""Carga de configuración (marca, programación) y rutas del proyecto."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Settings:
    root: Path
    brand: dict
    schedule: dict
    env: dict = field(default_factory=dict)

    # Rutas
    @property
    def templates_dir(self) -> Path:
        return self.root / "templates"

    @property
    def content_file(self) -> Path:
        return self.root / "content" / "posts.yaml"

    @property
    def hashtags_file(self) -> Path:
        return self.root / "content" / "hashtags.yaml"

    @property
    def facts_file(self) -> Path:
        return self.root / "content" / "datos.yaml"

    @property
    def state_file(self) -> Path:
        return self.root / "state" / "published.json"

    @property
    def fonts_dir(self) -> Path:
        return self.root / "brand" / "fonts"

    @property
    def site_dir(self) -> Path:
        return self.root / "site"

    # Variables de entorno (secretos y URL pública)
    def get_env(self, name: str, default: str | None = None) -> str | None:
        value = self.env.get(name, os.environ.get(name, default))
        if isinstance(value, str):
            value = value.strip()
        return value or default

    @property
    def public_base_url(self) -> str:
        # Si no hay variable PUBLIC_BASE_URL, se usa el dominio de la marca (marca.web).
        url = self.get_env("PUBLIC_BASE_URL") or str(self.brand.get("marca", {}).get("web") or "")
        return url.rstrip("/")


def load_settings(root: Path | None = None, env: dict | None = None) -> Settings:
    root = Path(root) if root else ROOT
    brand = load_yaml(root / "config" / "brand.yaml")
    schedule = load_yaml(root / "config" / "schedule.yaml")
    return Settings(root=root, brand=brand, schedule=schedule, env=env or {})
