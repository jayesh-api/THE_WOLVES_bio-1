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
        raw = os.getenv("DATABASE_URL", "").strip()
        if raw:
            return raw
        if (
            os.getenv("VERCEL")
            or os.getenv("VERCEL_ENV")
            or os.getenv("VERCEL_URL")
            or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        ):
            return "sqlite:////tmp/rehabtrack.db"
        return "sqlite:///./rehabtrack.db"

    @property
    def session_secret(self) -> str:
        return os.getenv("SESSION_SECRET", "dev-only-rehabtrack-session-secret")

    @property
    def gemini_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def gemini_model(self) -> str:
        return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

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

    @property
    def is_vercel_runtime(self) -> bool:
        return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV") or os.getenv("VERCEL_URL"))

    @property
    def auth_username(self) -> str:
        return os.getenv("APP_LOGIN_USERNAME", "").strip()

    @property
    def auth_password(self) -> str:
        return os.getenv("APP_LOGIN_PASSWORD", "")

    @property
    def auth_username_hash(self) -> str:
        return os.getenv("APP_LOGIN_USERNAME_HASH", "").strip()

    @property
    def auth_password_hash(self) -> str:
        return os.getenv("APP_LOGIN_PASSWORD_HASH", "").strip()

    @property
    def auth_configured(self) -> bool:
        has_user = bool(self.auth_username_hash or self.auth_username)
        has_pass = bool(self.auth_password_hash or self.auth_password)
        return has_user and has_pass

    @property
    def login_required(self) -> bool:
        return self.auth_configured or self.is_vercel_runtime


settings = Settings()


@lru_cache(maxsize=1)
def load_clinic_rules() -> dict[str, Any]:
    rules_path = BASE_DIR / "config" / "clinic_rules.yml"
    with rules_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("clinic_rules.yml must parse to a mapping")
    return data
