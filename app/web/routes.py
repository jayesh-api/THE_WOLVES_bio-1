from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.clinician_routes import _build_clinician_patient_payload, list_clinician_patients
from app.api.extras_routes import (
    SHOP_CATALOG,
    _build_bag_payload,
    _build_medications_payload,
    _build_notifications_payload,
)
from app.api.patient_routes import _build_patient_payload
from app.auth import get_optional_user, is_gate_authenticated
from app.config import settings
from app.db import get_db
from app.models import Patient, User

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.autoescape = True

router = APIRouter(tags=["web"])


def _demo_mode(request: Request) -> bool:
    return request.query_params.get("demo") != "0"


@router.get("/", response_class=HTMLResponse)
def signin_page(request: Request, db: Session = Depends(get_db)):
    locked = settings.login_required and not is_gate_authenticated(request)
    users = [] if locked else db.scalars(select(User).order_by(User.role.desc(), User.id)).all()
    return templates.TemplateResponse(
        request,
        "signin.html",
        {
            "users": users,
            "locked": locked,
            "login_required": settings.login_required,
            "auth_configured": settings.auth_configured,
            "demo_mode": _demo_mode(request),
        },
    )


@router.get("/patient", response_class=HTMLResponse)
def patient_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/", status_code=302)
    if user.role != "patient" or not user.patient_id:
        return RedirectResponse(url="/clinician", status_code=302)

    initial = _build_patient_payload(user.patient_id, db)
    initial["medications"] = _build_medications_payload(db, user.patient_id)
    initial["notifications"] = _build_notifications_payload(db, user.patient_id)
    return templates.TemplateResponse(
        request,
        "patient.html",
        {
            "user": user,
            "initial": initial,
            "initial_json": initial,
            "demo_mode": _demo_mode(request),
        },
    )


@router.get("/medications", response_class=HTMLResponse)
def medications_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/", status_code=302)
    if user.role != "patient" or not user.patient_id:
        return RedirectResponse(url="/clinician", status_code=302)

    initial = _build_patient_payload(user.patient_id, db)
    meds = _build_medications_payload(db, user.patient_id)
    notifs = _build_notifications_payload(db, user.patient_id)
    payload = {
        "patient": initial["patient"],
        "preferences": initial["preferences"],
        "sim_now": initial["sim_now"],
        "medications": meds,
        "notifications": notifs,
    }
    return templates.TemplateResponse(
        request,
        "medications.html",
        {
            "user": user,
            "initial": payload,
            "initial_json": payload,
            "demo_mode": _demo_mode(request),
        },
    )


@router.get("/shop", response_class=HTMLResponse)
def shop_page(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/", status_code=302)
    if user.role != "patient" or not user.patient_id:
        return RedirectResponse(url="/clinician", status_code=302)

    initial = _build_patient_payload(user.patient_id, db)
    bag = _build_bag_payload(db, user.patient_id)
    notifs = _build_notifications_payload(db, user.patient_id)
    payload = {
        "patient": initial["patient"],
        "preferences": initial["preferences"],
        "sim_now": initial["sim_now"],
        "catalog": SHOP_CATALOG,
        "bag": bag,
        "notifications": notifs,
    }
    return templates.TemplateResponse(
        request,
        "shop.html",
        {
            "user": user,
            "initial": payload,
            "initial_json": payload,
            "demo_mode": _demo_mode(request),
        },
    )


@router.get("/clinician", response_class=HTMLResponse)
def clinician_page(
    request: Request,
    patient_id: str | None = None,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/", status_code=302)
    if user.role != "clinician":
        raise HTTPException(status_code=403, detail="Clinician access required.")

    assigned = list_clinician_patients(user=user, db=db)
    patients_list = assigned["patients"]
    selected_id = patient_id or (patients_list[0]["id"] if patients_list else None)
    selected_payload = None
    if selected_id:
        pat = db.get(Patient, selected_id)
        if pat is None or pat.clinician_id != user.id:
            raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")
        selected_payload = _build_clinician_patient_payload(pat, db)

    return templates.TemplateResponse(
        request,
        "clinician.html",
        {
            "user": user,
            "patients_summary": assigned,
            "selected_patient": selected_payload,
            "demo_mode": _demo_mode(request),
            "olostep_configured": bool(settings.olostep_api_key),
        },
    )


_PWA_SW_JS = """const REJOY_SW_VERSION = 'rejoy-sw-v1';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(
          '<!doctype html><html><body style="font-family:system-ui;background:#FFF6E9;color:#1F2A44;padding:32px;text-align:center;"><h2>You are offline</h2><p>Check your internet connection and tap Retry.</p><button onclick="location.reload()" style="padding:12px 20px;border-radius:999px;background:#0E6B54;color:#FFF6E9;border:0;font-weight:600;">Retry</button></body></html>',
          { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
        )
      )
    );
  }
});
"""


@router.get("/manifest.webmanifest")
def pwa_manifest() -> JSONResponse:
    return JSONResponse(
        content={
            "id": "/",
            "name": "Rejoy — Guided Recovery",
            "short_name": "Rejoy",
            "description": "Guided rehabilitation exercise plans, medication reminders, and clinician check-ins.",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "display_override": ["standalone", "minimal-ui"],
            "background_color": "#FFF6E9",
            "theme_color": "#FFF6E9",
            "icons": [
                {
                    "src": "/static/icons/icon-192.png",
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any",
                },
                {
                    "src": "/static/icons/icon-512.png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any",
                },
                {
                    "src": "/static/icons/icon-maskable-512.png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "maskable",
                },
            ],
        },
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/sw.js")
def pwa_service_worker() -> Response:
    return Response(
        content=_PWA_SW_JS,
        media_type="application/javascript",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache",
        },
    )
