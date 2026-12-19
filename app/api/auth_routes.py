from __future__ import annotations

import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    clear_session_cookie,
    get_current_user,
    require_login_gate,
    set_gate_cookie,
    set_session_cookie,
    verify_login_credentials,
)
from app.config import settings
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
_RATE_WINDOW_S = 300.0
_MAX_FAILURES = 6


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class SwitchUserRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)


def _client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if fwd:
        return fwd
    return request.client.host if request.client else "unknown"


def _prune_failures(key: str, now: float) -> list[float]:
    recent = [ts for ts in _LOGIN_FAILURES.get(key, []) if now - ts < _RATE_WINDOW_S]
    if recent:
        _LOGIN_FAILURES[key] = recent
    else:
        _LOGIN_FAILURES.pop(key, None)
    return recent


def reset_login_rate_limits() -> None:
    _LOGIN_FAILURES.clear()


@router.post("/login")
def login_with_password(body: LoginRequest, request: Request, response: Response) -> dict:
    if not settings.login_required:
        set_session_cookie(response, "user-arjun", request=request)
        return {"ok": True, "redirect": "/"}

    if not settings.auth_configured:
        raise HTTPException(
            status_code=503,
            detail="Login credentials are not configured on this server.",
        )

    now = time.monotonic()
    key = _client_key(request)
    recent = _prune_failures(key, now)
    if len(recent) >= _MAX_FAILURES:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Wait 5 minutes and try again.",
        )

    if not verify_login_credentials(body.username, body.password):
        _LOGIN_FAILURES[key].append(now)
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    _LOGIN_FAILURES.pop(key, None)
    set_gate_cookie(response, request=request)
    return {"ok": True, "redirect": "/"}


@router.get("/users", dependencies=[Depends(require_login_gate)])
def list_demo_users(
    db: Session = Depends(get_db),
) -> dict:
    users = db.scalars(select(User).order_by(User.role.desc(), User.display_name)).all()
    return {
        "users": [
            {
                "id": u.id,
                "role": u.role,
                "display_name": u.display_name,
                "patient_id": u.patient_id,
            }
            for u in users
        ]
    }


@router.post("/switch", dependencies=[Depends(require_login_gate)])
def switch_user(
    body: SwitchUserRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=f"User '{body.user_id}' not found.")
    set_session_cookie(response, user.id, request=request)
    redirect_to = "/clinician" if user.role == "clinician" else "/patient"
    return {
        "user": {
            "id": user.id,
            "role": user.role,
            "display_name": user.display_name,
            "patient_id": user.patient_id,
        },
        "redirect": redirect_to,
    }


@router.get("/me")
def current_me(user: User = Depends(get_current_user)) -> dict:
    return {
        "id": user.id,
        "role": user.role,
        "display_name": user.display_name,
        "patient_id": user.patient_id,
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    clear_session_cookie(response)
    return {"ok": True, "redirect": "/"}
