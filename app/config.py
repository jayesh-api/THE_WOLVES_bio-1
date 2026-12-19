from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    @property
    def database_url(self) -> str:
        return os.getenv("DATABASE_URL", "sqlite:///./rehabtrack.db")

    @property
    def session_secret(self) -> str:
        return os.getenv("SESSION_SECRET", "dev-only-rehabtrack-session-secret")

    @property
    def gemini_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def gemini_model(self) -> str:
        return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    @property
    def olostep_api_key(self) -> str:
        return os.getenv("OLOSTEP_API_KEY", "").strip()

    @property
    def olostep_timeout_s(self) -> float:
        raw = os.getenv("OLOSTEP_TIMEOUT_S", "20")
        try:
            return float(raw)
        except ValueError:
            return 20.0


settings = Settings()


@lru_cache(maxsize=1)
def load_clinic_rules() -> dict[str, Any]:
    rules_path = BASE_DIR / "config" / "clinic_rules.yml"
    with rules_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("clinic_rules.yml must parse to a mapping")
    return data
