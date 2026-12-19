from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.graph import on_answer, on_report, on_upload
from app.auth import get_current_user, require_patient_access
from app.config import load_clinic_rules
from app.core.clock import format_dt, get_sim_now, parse_date, parse_dt
from app.core.reconciler import compute_patient_summary, get_patient_week_view
from app.db import get_db
from app.models import (
    ActivityEvent,
    Clarification,
    Flag,
    Message,
    PatientReport,
    PlannedSession,
    Setting,
    UploadLog,
    User,
)

router = APIRouter(prefix="/api/patients", tags=["patients"])


class UploadRequest(BaseModel):
    planned_session_id: str = Field(..., min_length=1, max_length=64)
    event_id: str | None = Field(default=None, max_length=128)
    performed_date: str = Field(..., min_length=1, max_length=16)
    completed_reps: int
    equipment_used: str = Field(..., min_length=1, max_length=128)
    source: str = Field(default="phone", min_length=1, max_length=64)


class ReportRequest(BaseModel):
    planned_session_id: str = Field(..., min_length=1, max_length=64)
    original_text: str = Field(..., min_length=1, max_length=2000)
    performed_date: str | None = Field(default=None, max_length=16)


class LogFormRequest(BaseModel):
    planned_session_id: str = Field(..., min_length=1, max_length=64)
    selected_completion: Literal["completed", "partial", "not_done"] | None = None
    completed_reps: int | None = None
    equipment_used: str | None = Field(default=None, max_length=128)
    performed_date: str | None = Field(default=None, max_length=16)
    original_text: str = Field(default="", max_length=2000)


class AnswerRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=500)


class PatientSettingsRequest(BaseModel):
    layout: Literal["auto", "desktop", "phone"] | None = None
    language: Literal["en", "hi", "mr"] | None = None


def _friendly_dt_label(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    dt = parse_dt(iso_str)
    return dt.strftime("%a %H:%M")


def _build_patient_payload(patient_id: str, db: Session) -> dict:
    patient = db.get(User, f"user-{patient_id}")
    from app.models import Patient

    pat = db.get(Patient, patient_id)
    now_dt = get_sim_now(db)
    appt_date = parse_date(pat.appointment_date)
    days_until = (appt_date - now_dt.date()).days

    sessions = get_patient_week_view(patient_id, db)
    summary = compute_patient_summary(patient_id, db)

    events = db.scalars(
        select(ActivityEvent).where(ActivityEvent.patient_id == patient_id).order_by(ActivityEvent.submitted_at.desc())
    ).all()
    uploads = db.scalars(
        select(UploadLog).where(UploadLog.patient_id == patient_id).order_by(UploadLog.id.desc())
    ).all()
    reports = db.scalars(
        select(PatientReport).where(PatientReport.patient_id == patient_id).order_by(PatientReport.id.desc())
    ).all()
    clarifs = db.scalars(
        select(Clarification).where(Clarification.patient_id == patient_id).order_by(Clarification.id.desc())
    ).all()
    flags = db.scalars(
        select(Flag).where(Flag.patient_id == patient_id).order_by(Flag.id.desc())
    ).all()
    messages = db.scalars(
        select(Message).where(Message.patient_id == patient_id).order_by(Message.id.desc())
    ).all()

    dup_events = {u.event_id for u in uploads if u.outcome == "duplicate_exact"}

    # Attach human-readable evidence list per session (same facts seen by clinician, no internal hypotheses)
    for sess in sessions:
        sid = sess["planned_session_id"]
        ev_items: list[dict] = []
        for e in events:
            if e.planned_session_id == sid:
                dup_note = " Counted once." if e.event_id in dup_events else ""
                ev_items.append(
                    {
                        "kind": "event",
                        "label": f"Phone upload {e.event_id}, {_friendly_dt_label(e.submitted_at)}.{dup_note}".strip(),
                        "detail": f"{e.completed_reps} reps · {e.equipment_used} · performed {e.performed_date}",
                    }
                )
        for r in reports:
            if r.planned_session_id == sid:
                ev_items.append(
                    {
                        "kind": "report",
                        "label": f"Report logged {_friendly_dt_label(r.reported_at)}",
                        "detail": r.original_text,
                    }
                )
        for c in clarifs:
            if c.planned_session_id == sid and c.status == "answered" and c.answer:
                ev_items.append(
                    {
                        "kind": "clarification",
                        "label": f"Clarification answered {_friendly_dt_label(c.answered_at)}",
                        "detail": c.answer,
                    }
                )
        sess["evidence_items"] = ev_items
        sess["logged_caption"] = (
            f"Logged {_friendly_dt_label(sess['submitted_at'])} for {parse_date(sess['performed_date']).strftime('%a')}"
            if sess["timeliness"] == "late" and sess["performed_date"] and sess["submitted_at"]
            else ""
        )

    red_flag_active = False
    for f in flags:
        if f.status == "open" and f.type == "discomfort":
            for r in reports:
                if f"report:{r.id}" in json.loads(f.evidence_json):
                    try:
                        if json.loads(r.extracted_json).get("red_flag"):
                            red_flag_active = True
                    except ValueError:
                        pass

    concerns_out = []
    for f in flags:
        if f.type in ("discomfort", "plan_change_request"):
            concerns_out.append(
                {
                    "id": f.id,
                    "planned_session_id": f.planned_session_id,
                    "type": f.type,
                    "status": f.status,
                    "status_label": (
                        "Reviewed by your clinician." if f.status == "reviewed" else "Sent to your clinician. Pending review."
                    ),
                    "created_at": f.created_at,
                }
            )

    rules_cfg = load_clinic_rules()
    layout_row = db.get(Setting, f"patient_layout:{patient_id}")
    layout_pref = layout_row.value if layout_row and layout_row.value in ("auto", "desktop", "phone") else "auto"
    lang_row = db.get(Setting, f"patient_language:{patient_id}")
    lang_pref = lang_row.value if lang_row and lang_row.value in ("en", "hi", "mr") else "en"
    return {
        "patient": {
            "id": pat.id,
            "name": pat.name,
            "appointment_date": pat.appointment_date,
            "days_until_appointment": days_until,
        },
        "preferences": {
            "layout": layout_pref,
            "language": lang_pref,
        },
        "sim_now": format_dt(now_dt),
        "sessions": sessions,
        "summary": summary,
        "clarifications": [
            {
                "id": c.id,
                "planned_session_id": c.planned_session_id,
                "question": c.question,
                "options": json.loads(c.options_json),
                "status": c.status,
                "answer": c.answer,
                "asked_at": c.asked_at,
                "answered_at": c.answered_at,
            }
            for c in clarifs
        ],
        "concerns": concerns_out,
        "messages": [
            {
                "id": m.id,
                "kind": m.kind,
                "body": m.body,
                "created_at": m.created_at,
            }
            for m in messages
        ],
        "red_flag_active": red_flag_active,
        "red_flag_banner": rules_cfg.get("emergency_banner_text") if red_flag_active else None,
        "user_display": patient.display_name if patient else pat.name,
    }


@router.get("/{patient_id}/week")
def get_patient_week(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    return _build_patient_payload(patient_id, db)


@router.post("/{patient_id}/uploads")
def post_patient_upload(
    patient_id: str,
    body: UploadRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    now_dt = get_sim_now(db)
    ev_id = body.event_id or f"EVT-{uuid.uuid4().hex[:8].upper()}"
    res = on_upload(
        db,
        {
            "patient_id": patient_id,
            "planned_session_id": body.planned_session_id,
            "event_id": ev_id,
            "performed_date": body.performed_date,
            "completed_reps": body.completed_reps,
            "equipment_used": body.equipment_used,
            "source": body.source,
        },
        now_dt,
    )
    if res["rejected"]:
        raise HTTPException(status_code=422, detail=res["error"] or "Invalid upload.")
    week = _build_patient_payload(patient_id, db)
    session_row = next((s for s in week["sessions"] if s["planned_session_id"] == body.planned_session_id), None)
    return {
        "outcome": res["outcome"],
        "duplicate_exact": res["duplicate_exact"],
        "message": res["message"],
        "session": session_row,
        "summary": week["summary"],
        "week": week,
    }


@router.post("/{patient_id}/reports")
def post_patient_report(
    patient_id: str,
    body: ReportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    now_dt = get_sim_now(db)
    res = on_report(
        db,
        patient_id=patient_id,
        planned_session_id=body.planned_session_id,
        original_text=body.original_text,
        now=now_dt,
        performed_date=body.performed_date,
    )
    if res["rejected"]:
        raise HTTPException(status_code=422, detail=res["error"] or "Invalid report.")
    week = _build_patient_payload(patient_id, db)
    session_row = next((s for s in week["sessions"] if s["planned_session_id"] == body.planned_session_id), None)
    return {
        **res,
        "session": session_row,
        "week": week,
    }


@router.post("/{patient_id}/log")
def post_patient_log_form(
    patient_id: str,
    body: LogFormRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Unified patient Log form endpoint supporting completion buttons, reps, equipment, date, and free text."""
    require_patient_access(patient_id, user, db)
    now_dt = get_sim_now(db)
    rules_cfg = load_clinic_rules()
    max_reps = int(rules_cfg.get("max_reps", 100))
    max_chars = int(rules_cfg.get("max_report_chars", 1000))

    planned = db.get(PlannedSession, body.planned_session_id)
    if planned is None or planned.patient_id != patient_id:
        raise HTTPException(status_code=422, detail="Pick a session from your plan.")

    if body.completed_reps is not None and (body.completed_reps < 0 or body.completed_reps > max_reps):
        raise HTTPException(status_code=422, detail="Reps can be 0 to 100. Please check the number.")

    if body.performed_date:
        try:
            perf_d = parse_date(body.performed_date)
        except ValueError:
            raise HTTPException(status_code=422, detail="Please choose a valid date.")
        if perf_d > now_dt.date():
            raise HTTPException(status_code=422, detail="That day hasn't happened yet. Pick today or an earlier day.")

    trimmed_text = body.original_text.strip()
    if len(body.original_text) > max_chars:
        raise HTTPException(status_code=422, detail="That's a bit long. Please keep it under 1,000 characters.")

    if not trimmed_text and body.selected_completion is None and body.completed_reps is None:
        raise HTTPException(status_code=422, detail="Select what happened or write a short note first.")

    text_to_send = trimmed_text
    if not text_to_send:
        if body.selected_completion == "completed":
            text_to_send = "Completed the session."
        elif body.selected_completion == "partial":
            text_to_send = "I did part of the session."
        elif body.selected_completion == "not_done":
            text_to_send = "I did not do this session."
        else:
            text_to_send = f"Logged {body.completed_reps} reps."

    # If user gave explicit structured reps + equipment (and didn't pick not_done), ingest activity event if appropriate
    upload_res = None
    if body.completed_reps is not None and body.selected_completion != "not_done":
        eq = (body.equipment_used or planned.prescribed_equipment).strip()
        perf_str = body.performed_date or planned.scheduled_date
        upload_res = on_upload(
            db,
            {
                "patient_id": patient_id,
                "planned_session_id": body.planned_session_id,
                "event_id": f"LOG-{uuid.uuid4().hex[:8].upper()}",
                "performed_date": perf_str,
                "completed_reps": body.completed_reps,
                "equipment_used": eq,
                "source": "patient_log",
            },
            now_dt,
        )
        if upload_res["rejected"]:
            raise HTTPException(status_code=422, detail=upload_res["error"])

    report_res = None
    if trimmed_text or body.selected_completion is not None:
        # Compose contextual report if user selected a radio button without contradicting reps
        combined_text = trimmed_text
        if not combined_text:
            combined_text = text_to_send
            if body.equipment_used and body.equipment_used != planned.prescribed_equipment:
                combined_text += f" Used {body.equipment_used}."
            if body.completed_reps is not None and body.selected_completion != "not_done":
                combined_text += f" ({body.completed_reps} reps)"

        explicit_eq = (
            body.equipment_used.strip()
            if body.equipment_used and body.equipment_used.strip() and body.selected_completion != "not_done"
            else None
        )
        report_res = on_report(
            db,
            patient_id=patient_id,
            planned_session_id=body.planned_session_id,
            original_text=combined_text,
            now=now_dt,
            performed_date=body.performed_date,
            equipment_used=explicit_eq,
        )
        if report_res["rejected"]:
            raise HTTPException(status_code=422, detail=report_res["error"])

    week = _build_patient_payload(patient_id, db)
    session_row = next((s for s in week["sessions"] if s["planned_session_id"] == body.planned_session_id), None)

    next_steps: list[str] = []
    if upload_res and upload_res.get("duplicate_exact"):
        next_steps.append("This matches a record we already have.")
    if session_row and session_row["concern"] == "discomfort":
        next_steps.append("Sent to your clinician. Pending review.")
    if report_res and report_res.get("extraction", {}).get("wants_plan_change"):
        next_steps.append("We've passed your request to your clinician. Your plan has not changed.")
    if not next_steps:
        next_steps.append("Your plan has not changed.")

    return {
        "session": session_row,
        "original_text": trimmed_text or text_to_send,
        "next_steps": next_steps,
        "red_flag": bool(report_res and report_res.get("red_flag")),
        "banner": report_res.get("banner") if report_res else None,
        "duplicate_exact": bool(upload_res and upload_res.get("duplicate_exact")),
        "toast": "Counted once." if (upload_res and upload_res.get("duplicate_exact")) else "Saved.",
        "week": week,
    }


@router.post("/{patient_id}/clarifications/{clarification_id}/answer")
def post_clarification_answer(
    patient_id: str,
    clarification_id: int,
    body: AnswerRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    clarif = db.get(Clarification, clarification_id)
    if clarif is None or clarif.patient_id != patient_id:
        raise HTTPException(status_code=404, detail="Clarification not found.")
    now_dt = get_sim_now(db)
    res = on_answer(db, clarification_id, body.answer, now_dt)
    if res["rejected"]:
        raise HTTPException(status_code=422, detail=res["error"] or "Invalid answer.")
    week = _build_patient_payload(patient_id, db)
    return {
        **res,
        "toast": "Answer sent.",
        "week": week,
    }


@router.get("/{patient_id}/settings")
def get_patient_settings(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    row = db.get(Setting, f"patient_layout:{patient_id}")
    layout_val = row.value if row and row.value in ("auto", "desktop", "phone") else "auto"
    lang_row = db.get(Setting, f"patient_language:{patient_id}")
    lang_val = lang_row.value if lang_row and lang_row.value in ("en", "hi", "mr") else "en"
    return {"layout": layout_val, "language": lang_val}


def _upsert_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


@router.post("/{patient_id}/settings")
def update_patient_settings(
    patient_id: str,
    body: PatientSettingsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    if body.layout is not None:
        _upsert_setting(db, f"patient_layout:{patient_id}", body.layout)
    if body.language is not None:
        _upsert_setting(db, f"patient_language:{patient_id}", body.language)
    db.commit()

    layout_row = db.get(Setting, f"patient_layout:{patient_id}")
    lang_row = db.get(Setting, f"patient_language:{patient_id}")
    return {
        "layout": layout_row.value if layout_row else "auto",
        "language": lang_row.value if lang_row else "en",
        "toast": "Settings saved.",
    }
