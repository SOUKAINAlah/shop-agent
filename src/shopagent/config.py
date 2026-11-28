"""Chargement de config.yaml et des variables d'environnement (.env)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Charge .env puis config.yaml (par défaut à la racine du projet)."""
    load_dotenv(ROOT / ".env")
    cfg_path = Path(path) if path else ROOT / "config.yaml"
    with open(cfg_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_env(name: str, default: str | None = None) -> str | None:
    """Lit une variable d'environnement (ex. une clé API)."""
    return os.environ.get(name, default)
