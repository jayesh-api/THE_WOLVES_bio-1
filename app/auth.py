from __future__ import annotations

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Patient, User

SESSION_COOKIE_NAME = "rehabtrack_session"
SESSION_MAX_AGE_S = 60 * 60 * 24 * 7


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="rehabtrack-auth")


def sign_user_cookie(user_id: str) -> str:
    return _serializer().dumps({"user_id": user_id})


def verify_user_cookie(token: str) -> str | None:
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE_S)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    uid = data.get("user_id")
    return str(uid) if uid else None


def set_session_cookie(response: Response, user_id: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sign_user_cookie(user_id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE_S,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    user_id = verify_user_cookie(token)
    if not user_id:
        return None
    return db.get(User, user_id)


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def require_clinician(user: User = Depends(get_current_user)) -> User:
    if user.role != "clinician":
        raise HTTPException(status_code=403, detail="Clinician access required.")
    return user


def require_patient_access(patient_id: str, user: User, db: Session) -> Patient:
    if user.role == "patient":
        if user.patient_id != patient_id:
            raise HTTPException(status_code=403, detail="Patients may access only their own data.")
        patient = db.get(Patient, patient_id)
        if patient is None:
            raise HTTPException(status_code=404, detail="Patient not found.")
        return patient

    if user.role == "clinician":
        patient = db.get(Patient, patient_id)
        if patient is None or patient.clinician_id != user.id:
            raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")
        return patient

    raise HTTPException(status_code=403, detail="Access denied.")
