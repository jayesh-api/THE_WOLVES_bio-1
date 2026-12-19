from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_clinician
from app.config import load_clinic_rules, settings
from app.core.clinician_actions import add_clinician_note, mark_flag_reviewed, request_clarification
from app.core.clock import format_dt, get_sim_now, parse_date, parse_dt
from app.core.interpreter import write_clinician_summary
from app.core.reconciler import compute_patient_summary, get_clinician_patient_week
from app.db import get_db
from app.integrations.refresh import get_references_for_topics, get_sources_status
from app.models import (
    ActivityEvent,
    AgentRun,
    AuditLog,
    Clarification,
    ClinicianNote,
    DecisionReport,
    Flag,
    Message,
    Patient,
    PatientReport,
    PlannedSession,
    UploadLog,
    User,
)

router = APIRouter(tags=["clinician"])

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
FLAG_LABELS = {
    "discomfort": "Discomfort",
    "unresolved_gap": "Unresolved gap",
    "conflict": "Records disagree",
    "repeated_incomplete": "Repeated incomplete sessions",
    "plan_change_request": "Plan change request",
}
ALL_NODES = [
    ("validate", "Validate"),
    ("dedupe", "Dedupe"),
    ("interpret", "Interpret"),
    ("persist_inputs", "Save inputs"),
    ("reconcile", "Reconcile"),
    ("assess", "Assess"),
    ("act", "Act"),
    ("summarise", "Summarise"),
    ("finish", "Finish"),
]


class ReviewRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class NoteRequest(BaseModel):
    note: str = Field(..., min_length=1, max_length=1000)


class ClarificationRequest(BaseModel):
    planned_session_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1, max_length=500)


def _friendly_dt(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    return parse_dt(iso_str).strftime("%a %H:%M")


def _build_clinician_patient_payload(patient: Patient, db: Session) -> dict[str, Any]:
    now_dt = get_sim_now(db)
    appt_days = (parse_date(patient.appointment_date) - now_dt.date()).days

    sessions = get_clinician_patient_week(patient.id, db)
    summary = compute_patient_summary(patient.id, db)

    events = db.scalars(
        select(ActivityEvent).where(ActivityEvent.patient_id == patient.id).order_by(ActivityEvent.submitted_at.desc())
    ).all()
    reports = db.scalars(
        select(PatientReport).where(PatientReport.patient_id == patient.id).order_by(PatientReport.id.desc())
    ).all()
    report_map = {r.id: r for r in reports}
    uploads = db.scalars(
        select(UploadLog).where(UploadLog.patient_id == patient.id).order_by(UploadLog.id.desc())
    ).all()
    flags = db.scalars(
        select(Flag).where(Flag.patient_id == patient.id)
    ).all()
    clarifs = db.scalars(
        select(Clarification).where(Clarification.patient_id == patient.id).order_by(Clarification.id.desc())
    ).all()
    messages = db.scalars(
        select(Message).where(Message.patient_id == patient.id).order_by(Message.id.desc())
    ).all()

    # Performed vs submitted line per session
    for sess in sessions:
        sid = sess["planned_session_id"]
        sess_ev = [e for e in events if e.planned_session_id == sid]
        sess_rep = [r for r in reports if r.planned_session_id == sid]
        if sess_ev:
            e = sess_ev[0]
            perf_day = parse_date(e.performed_date).strftime("%a")
            sub_lbl = _friendly_dt(e.submitted_at)
            sess["timing_line"] = f"Performed {perf_day}, uploaded {sub_lbl}"
        elif sess_rep:
            r = sess_rep[0]
            sess["timing_line"] = f"Patient-reported, {_friendly_dt(r.reported_at)}"
        elif sess["completion"] == "clarification" or sess["completion_source"] == "clarification":
            sess["timing_line"] = f"Confirmed by patient, {_friendly_dt(sess['submitted_at'])}"
        else:
            sess["timing_line"] = ""

    # Serialize flags with quote, extraction_method, notes, decision report, node path stepper
    open_flags_out: list[dict[str, Any]] = []
    reviewed_flags_out: list[dict[str, Any]] = []

    sorted_flags = sorted(
        flags,
        key=lambda f: (PRIORITY_ORDER.get(f.priority, 9), f.created_at, f.id),
    )
    for f in sorted_flags:
        ev_ids = json.loads(f.evidence_json)
        quote_text = None
        quote_meta = None
        extraction_method = None
        is_red_flag = False
        for eid in ev_ids:
            if eid.startswith("report:"):
                rid = int(eid.split(":", 1)[1])
                rep = report_map.get(rid)
                if rep:
                    quote_text = rep.original_text
                    extraction_method = rep.extraction_method
                    quote_meta = (
                        f"{patient.name} · {_friendly_dt(rep.reported_at)} · typed in Log · "
                        f"Structured with {'LLM' if rep.extraction_method == 'llm' else 'rules'}"
                    )
                    try:
                        if json.loads(rep.extracted_json).get("red_flag"):
                            is_red_flag = True
                    except ValueError:
                        pass
                    break

        dr = db.scalar(select(DecisionReport).where(DecisionReport.flag_id == f.id))
        node_path: list[str] = []
        if dr:
            run = db.get(AgentRun, dr.agent_run_id)
            if run:
                node_path = json.loads(run.node_path_json)

        notes = db.scalars(
            select(ClinicianNote).where(ClinicianNote.flag_id == f.id).order_by(ClinicianNote.id)
        ).all()

        topics: list[str] = []
        if is_red_flag:
            topics.append("red_flag")
        if f.type == "discomfort":
            topics.append("discomfort")

        public_refs = get_references_for_topics(db, topics, limit=3)

        card = {
            "id": f.id,
            "planned_session_id": f.planned_session_id,
            "type": f.type,
            "type_label": FLAG_LABELS.get(f.type, f.type),
            "priority": f.priority,
            "status": f.status,
            "reason": f.reason,
            "evidence_ids": ev_ids,
            "created_at": f.created_at,
            "created_label": _friendly_dt(f.created_at),
            "reviewed_at": f.reviewed_at,
            "reviewed_by": f.reviewed_by,
            "is_red_flag": is_red_flag,
            "topics": topics,
            "quote_text": quote_text,
            "quote_meta": quote_meta,
            "extraction_method": extraction_method,
            "notes": [
                {"id": n.id, "clinician_id": n.clinician_id, "note": n.note, "created_at": n.created_at}
                for n in notes
            ],
            "decision_report": {
                "observation": dr.observation,
                "evidence": dr.evidence,
                "decision": dr.decision,
                "action": dr.action,
                "treatment_change": dr.treatment_change,
                "review_status": "Reviewed" if f.status == "reviewed" else "Needs review",
                "public_references": public_refs,
                "steps": [
                    {"id": nid, "label": nlabel, "visited": nid in node_path}
                    for nid, nlabel in ALL_NODES
                ],
            }
            if dr
            else None,
        }
        if f.status == "open":
            open_flags_out.append(card)
        else:
            reviewed_flags_out.append(card)

    agent_summary = write_clinician_summary(
        patient.name,
        summary,
        [f["reason"] for f in open_flags_out],
        llm_client=None,
    )

    # Live "Without vs With RehabTrack" comparison (no hardcoding)
    planned_all = db.scalars(
        select(PlannedSession).where(PlannedSession.patient_id == patient.id).order_by(PlannedSession.scheduled_date)
    ).all()
    today_d = now_dt.date()
    naive_completed = sum(
        1 for u in uploads if u.outcome in ("accepted", "duplicate_exact", "accepted_conflict")
    )
    events_by_sess = {e.planned_session_id for e in events}
    naive_reminders = sum(
        1
        for p in planned_all
        if parse_date(p.scheduled_date) < today_d and p.id not in events_by_sess
    )
    rehab_reminders = sum(1 for m in messages if m.kind == "reminder")
    rehab_concerns = len([f for f in flags if f.type == "discomfort"])

    comparison = {
        "completed": {"naive": naive_completed, "rehab": summary["completed"], "reason": "Duplicate counted once."},
        "reminders": {
            "naive": naive_reminders,
            "rehab": rehab_reminders,
            "reason": "A question first. No reminder for a discomfort day.",
        },
        "concerns": {
            "naive": 0,
            "rehab": rehab_concerns,
            "reason": "Discomfort sent to a clinician.",
        },
    }

    # Audit log rows (patient-specific + system rows)
    audit_rows = db.scalars(
        select(AuditLog)
        .where((AuditLog.patient_id == patient.id) | (AuditLog.patient_id.is_(None)))
        .order_by(AuditLog.id.desc())
    ).all()
    grouped_audit: dict[str, list[dict[str, Any]]] = {"agent": [], "patient": [], "clinician": [], "system": []}
    for row in audit_rows:
        bucket = row.actor if row.actor in grouped_audit else "system"
        grouped_audit[bucket].append(
            {
                "id": row.id,
                "ts": row.ts,
                "ts_label": _friendly_dt(row.ts),
                "actor": row.actor,
                "action": row.action,
                "reason": row.reason,
                "patient_id": row.patient_id,
            }
        )

    rules_cfg = load_clinic_rules()
    sources_status = get_sources_status(db)
    return {
        "patient": {
            "id": patient.id,
            "name": patient.name,
            "appointment_date": patient.appointment_date,
            "days_until_appointment": appt_days,
        },
        "sim_now": format_dt(now_dt),
        "agent_summary": agent_summary,
        "sessions": sessions,
        "summary": summary,
        "open_flags": open_flags_out,
        "reviewed_flags": reviewed_flags_out,
        "clarifications": [
            {
                "id": c.id,
                "planned_session_id": c.planned_session_id,
                "question": c.question,
                "status": c.status,
                "answer": c.answer,
                "asked_at": c.asked_at,
                "answered_at": c.answered_at,
            }
            for c in clarifs
        ],
        "upload_history": [
            {
                "id": u.id,
                "received_at": u.received_at,
                "received_label": _friendly_dt(u.received_at),
                "event_id": u.event_id,
                "outcome": u.outcome,
                "note": u.note,
            }
            for u in uploads
        ],
        "comparison": comparison,
        "audit_log": grouped_audit,
        "clinic_rules": rules_cfg["rules"],
        "red_flag_phrases": rules_cfg.get("red_flag_phrases", []),
        "sources_status": sources_status,
        "olostep_configured": bool(settings.olostep_api_key),
    }


@router.get("/api/clinician/patients")
def list_clinician_patients(
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    patients = db.scalars(
        select(Patient).where(Patient.clinician_id == user.id).order_by(Patient.id)
    ).all()
    items = []
    for pat in patients:
        summary = compute_patient_summary(pat.id, db)
        open_flags = db.scalars(
            select(Flag).where(Flag.patient_id == pat.id, Flag.status == "open")
        ).all()
        top_priority = None
        if any(f.priority == "high" for f in open_flags):
            top_priority = "high"
        elif any(f.priority == "medium" for f in open_flags):
            top_priority = "medium"
        elif open_flags:
            top_priority = "low"
        week = get_clinician_patient_week(pat.id, db)
        items.append(
            {
                "id": pat.id,
                "name": pat.name,
                "appointment_date": pat.appointment_date,
                "open_review_count": len(open_flags),
                "top_priority": top_priority,
                "summary": summary,
                "day_dots": [
                    {
                        "day": parse_date(s["scheduled_date"]).strftime("%a"),
                        "completion": s["completion"],
                        "concern": s["concern"],
                    }
                    for s in week
                ],
            }
        )
    return {"clinician": {"id": user.id, "display_name": user.display_name}, "patients": items}


@router.get("/api/clinician/patients/{patient_id}")
def get_clinician_patient(
    patient_id: str,
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    patient = db.get(Patient, patient_id)
    if patient is None or patient.clinician_id != user.id:
        raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")
    return _build_clinician_patient_payload(patient, db)


@router.post("/api/flags/{flag_id}/review")
def review_flag(
    flag_id: int,
    body: ReviewRequest,
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    flag = db.get(Flag, flag_id)
    if flag is None:
        raise HTTPException(status_code=404, detail="Flag not found.")
    patient = db.get(Patient, flag.patient_id)
    if patient is None or patient.clinician_id != user.id:
        raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")

    now_dt = get_sim_now(db)
    updated = mark_flag_reviewed(db, flag_id, user.id, now_dt, note=body.note)
    return {
        "flag_id": updated.id,
        "status": updated.status,
        "reviewed_at": updated.reviewed_at,
        "toast": "Marked reviewed.",
    }


@router.post("/api/flags/{flag_id}/notes")
def add_note_to_flag(
    flag_id: int,
    body: NoteRequest,
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    flag = db.get(Flag, flag_id)
    if flag is None:
        raise HTTPException(status_code=404, detail="Flag not found.")
    patient = db.get(Patient, flag.patient_id)
    if patient is None or patient.clinician_id != user.id:
        raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")

    now_dt = get_sim_now(db)
    note = add_clinician_note(db, flag_id, user.id, body.note, now_dt)
    return {
        "note_id": note.id,
        "flag_id": flag_id,
        "toast": "Note added.",
    }


@router.post("/api/clinician/patients/{patient_id}/clarifications")
def clinician_request_clarification(
    patient_id: str,
    body: ClarificationRequest,
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    patient = db.get(Patient, patient_id)
    if patient is None or patient.clinician_id != user.id:
        raise HTTPException(status_code=403, detail="Clinician may access only assigned patients.")

    planned = db.get(PlannedSession, body.planned_session_id)
    if planned is None or planned.patient_id != patient_id:
        raise HTTPException(status_code=422, detail="Unknown planned session for this patient.")

    now_dt = get_sim_now(db)
    clarif = request_clarification(db, patient_id, body.planned_session_id, user.id, body.question, now_dt)
    return {
        "clarification_id": clarif.id,
        "toast": f"Request sent to {patient.name}.",
    }
