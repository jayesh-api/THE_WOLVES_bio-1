from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import clear_session_cookie, get_current_user, set_session_cookie
from app.db import get_db
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SwitchUserRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)


@router.get("/users")
def list_demo_users(db: Session = Depends(get_db)) -> dict:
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


@router.post("/switch")
def switch_user(body: SwitchUserRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=f"User '{body.user_id}' not found.")
    set_session_cookie(response, user.id)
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
    return {"ok": True}
