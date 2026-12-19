from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import load_clinic_rules
from app.core.clock import format_dt, parse_dt
from app.core.reconciler import reconcile_week
from app.models import AuditLog, Clarification, ClinicianNote, Flag, Message


def mark_flag_reviewed(
    db: Session,
    flag_id: int,
    clinician_id: str,
    now: datetime,
    note: str | None = None,
) -> Flag:
    """Mark an open flag reviewed, optionally add a clinician note, and re-reconcile."""
    flag = db.get(Flag, flag_id)
    if flag is None:
        raise ValueError(f"Unknown flag {flag_id}")

    now_dt = parse_dt(now)
    now_str = format_dt(now_dt)

    if flag.status != "reviewed":
        flag.status = "reviewed"
        flag.reviewed_at = now_str
        flag.reviewed_by = clinician_id

    if note and note.strip():
        db.add(
            ClinicianNote(
                flag_id=flag.id,
                clinician_id=clinician_id,
                note=note.strip(),
                created_at=now_str,
            )
        )

    db.add(
        AuditLog(
            ts=now_str,
            actor="clinician",
            patient_id=flag.patient_id,
            action="flag_reviewed",
            reason=f"Flag #{flag.id} ({flag.type}) marked reviewed by {clinician_id}.",
            ref_json=json.dumps({"flag_id": flag.id, "type": flag.type}),
        )
    )
    db.flush()
    reconcile_week(flag.patient_id, now_dt, db)
    db.commit()
    return flag


def add_clinician_note(
    db: Session,
    flag_id: int,
    clinician_id: str,
    note: str,
    now: datetime,
) -> ClinicianNote:
    """Attach a clinician note to a flag without altering patient text or prescribed plan."""
    flag = db.get(Flag, flag_id)
    if flag is None:
        raise ValueError(f"Unknown flag {flag_id}")
    if not note or not note.strip():
        raise ValueError("Note cannot be empty")

    now_str = format_dt(parse_dt(now))
    c_note = ClinicianNote(
        flag_id=flag.id,
        clinician_id=clinician_id,
        note=note.strip(),
        created_at=now_str,
    )
    db.add(c_note)
    db.flush()
    db.add(
        AuditLog(
            ts=now_str,
            actor="clinician",
            patient_id=flag.patient_id,
            action="clinician_note_added",
            reason=f"Clinician {clinician_id} added a note to flag #{flag.id}.",
            ref_json=json.dumps({"flag_id": flag.id, "note_id": c_note.id}),
        )
    )
    db.commit()
    return c_note


def request_clarification(
    db: Session,
    patient_id: str,
    planned_session_id: str,
    clinician_id: str,
    question: str,
    now: datetime,
) -> Clarification:
    """Clinician requests clarification, creating a Clarification row and a patient message."""
    if not question or not question.strip():
        raise ValueError("Clarification question cannot be empty")

    now_str = format_dt(parse_dt(now))
    options = load_clinic_rules().get("clarification_options", [])
    clarif = Clarification(
        patient_id=patient_id,
        planned_session_id=planned_session_id,
        question=question.strip(),
        options_json=json.dumps(options),
        status="pending",
        asked_at=now_str,
    )
    db.add(clarif)
    db.flush()

    db.add(
        Message(
            patient_id=patient_id,
            kind="clinician_request",
            body=question.strip(),
            created_at=now_str,
        )
    )
    db.add(
        AuditLog(
            ts=now_str,
            actor="clinician",
            patient_id=patient_id,
            action="clinician_requested_clarification",
            reason=f"Clinician {clinician_id} requested clarification for {planned_session_id}.",
            ref_json=json.dumps({"clarification_id": clarif.id, "planned_session_id": planned_session_id}),
        )
    )
    db.commit()
    return clarif
