from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Patient, User

SESSION_COOKIE_NAME = "rehabtrack_session"
SESSION_GATE_COOKIE_NAME = "rehabtrack_gate"
SESSION_MAX_AGE_S = 60 * 60 * 24 * 7
PBKDF2_ITERATIONS = 260_000


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="rehabtrack-auth")


def _gate_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="rehabtrack-gate-v1")


def hash_secret(value: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_secret(candidate: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        if iterations < 10_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", candidate.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _credential_fingerprint() -> str:
    raw = "|".join(
        [
            settings.auth_username_hash,
            settings.auth_password_hash,
            settings.auth_username,
            settings.auth_password,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def verify_login_credentials(username: str, password: str) -> bool:
    if not settings.auth_configured:
        return False
    clean_user = (username or "").strip()

    if settings.auth_username_hash:
        user_ok = verify_secret(clean_user, settings.auth_username_hash)
    else:
        user_ok = hmac.compare_digest(clean_user.encode("utf-8"), settings.auth_username.encode("utf-8"))

    if settings.auth_password_hash:
        pass_ok = verify_secret(password or "", settings.auth_password_hash)
    else:
        pass_ok = hmac.compare_digest((password or "").encode("utf-8"), settings.auth_password.encode("utf-8"))

    return bool(user_ok and pass_ok)


def _is_https_request(request: Request | None) -> bool:
    if request is None:
        return False
    if request.url.scheme == "https":
        return True
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https"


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


def sign_gate_cookie() -> str:
    return _gate_serializer().dumps({"gate": "ok", "v": _credential_fingerprint()})


def verify_gate_cookie(token: str) -> bool:
    if not settings.auth_configured:
        return False
    try:
        data = _gate_serializer().loads(token, max_age=SESSION_MAX_AGE_S)
    except (BadSignature, SignatureExpired):
        return False
    if not isinstance(data, dict) or data.get("gate") != "ok":
        return False
    return hmac.compare_digest(str(data.get("v", "")), _credential_fingerprint())


def is_gate_authenticated(request: Request) -> bool:
    if not settings.login_required:
        return True
    token = request.cookies.get(SESSION_GATE_COOKIE_NAME)
    if not token:
        return False
    return verify_gate_cookie(token)


def set_gate_cookie(response: Response, request: Request | None = None) -> None:
    response.set_cookie(
        key=SESSION_GATE_COOKIE_NAME,
        value=sign_gate_cookie(),
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        max_age=SESSION_MAX_AGE_S,
        path="/",
    )


def set_session_cookie(response: Response, user_id: str, request: Request | None = None) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sign_user_cookie(user_id),
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        max_age=SESSION_MAX_AGE_S,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=SESSION_GATE_COOKIE_NAME, path="/")


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    if not is_gate_authenticated(request):
        return None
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


def require_login_gate(request: Request) -> None:
    if not is_gate_authenticated(request):
        raise HTTPException(status_code=401, detail="Login required.")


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
