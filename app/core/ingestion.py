from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import load_clinic_rules
from app.core.clock import format_dt, parse_date, parse_dt
from app.core.hashing import compute_payload_hash, short_hash
from app.models import ActivityEvent, Clarification, Flag, Patient, PlannedSession, UploadLog


class UploadPayload(BaseModel):
    patient_id: str = Field(..., min_length=1, max_length=64)
    planned_session_id: str = Field(..., min_length=1, max_length=64)
    event_id: str = Field(..., min_length=1, max_length=128)
    performed_date: str = Field(..., min_length=1, max_length=16)
    completed_reps: int
    equipment_used: str = Field(..., min_length=1, max_length=128)
    source: str = Field(default="phone", min_length=1, max_length=64)


@dataclass
class IngestionResult:
    outcome: Literal["accepted", "duplicate_exact", "accepted_conflict", "rejected_invalid"]
    upload_log_id: int
    event_id: str
    payload_hash: str
    message: str
    conflict_reason: str | None = None


def _safe_hash_from_raw(raw: UploadPayload | dict[str, Any]) -> tuple[str, str, str, str]:
    if isinstance(raw, UploadPayload):
        patient_id = raw.patient_id
        session_id = raw.planned_session_id
        event_id = raw.event_id
        p_hash = compute_payload_hash(
            raw.patient_id,
            raw.planned_session_id,
            raw.performed_date,
            raw.completed_reps,
            raw.equipment_used,
        )
        return patient_id, session_id, event_id, p_hash

    patient_id = str(raw.get("patient_id", ""))
    session_id = str(raw.get("planned_session_id", ""))
    event_id = str(raw.get("event_id", ""))
    try:
        reps = int(raw.get("completed_reps", -1))
    except (TypeError, ValueError):
        reps = -1
    p_hash = compute_payload_hash(
        patient_id,
        session_id,
        str(raw.get("performed_date", "")),
        reps,
        str(raw.get("equipment_used", "")),
    )
    return patient_id, session_id, event_id, p_hash


def _record_upload_log(
    db: Session,
    *,
    received_at: str,
    patient_id: str,
    event_id: str,
    payload_hash: str,
    outcome: str,
    note: str,
) -> UploadLog:
    row = UploadLog(
        received_at=received_at,
        patient_id=patient_id,
        event_id=event_id,
        payload_hash=payload_hash,
        outcome=outcome,
        note=note,
    )
    db.add(row)
    db.flush()
    return row


def _ensure_conflict_flag_and_clarification(
    db: Session,
    *,
    patient_id: str,
    planned_session_id: str,
    events: list[ActivityEvent],
    now_str: str,
) -> None:
    evidence_ids = sorted(f"event:{e.event_id}" for e in events)
    ev_sig = short_hash(",".join(evidence_ids))
    dedupe_key = f"{patient_id}:{planned_session_id}:conflict:{ev_sig}"

    existing_flag = db.scalar(select(Flag).where(Flag.dedupe_key == dedupe_key))
    if existing_flag is None:
        rules = load_clinic_rules()
        priority = rules["rules"]["conflict"]["priority"]
        summary_parts = [
            f"{e.event_id} ({e.completed_reps} reps, {e.equipment_used})"
            for e in sorted(events, key=lambda x: x.event_id)
        ]
        db.add(
            Flag(
                patient_id=patient_id,
                planned_session_id=planned_session_id,
                type="conflict",
                priority=priority,
                status="open",
                reason=f"Conflicting uploads received for session {planned_session_id}: {'; '.join(summary_parts)}.",
                evidence_json=json.dumps(evidence_ids),
                dedupe_key=dedupe_key,
                created_at=now_str,
            )
        )

    # Evidence closes any non-conflict pending clarification for this session
    pending_list = db.scalars(
        select(Clarification).where(
            Clarification.patient_id == patient_id,
            Clarification.planned_session_id == planned_session_id,
            Clarification.status == "pending",
        )
    ).all()

    has_conflict_clarification = False
    for clarif in pending_list:
        if "Which record is right?" in clarif.question:
            has_conflict_clarification = True
        else:
            clarif.status = "answered"
            clarif.answer = "Superseded by conflicting upload evidence"
            clarif.answered_at = now_str

    if not has_conflict_clarification:
        options = [
            f"{e.completed_reps} reps with {e.equipment_used} ({e.event_id})"
            for e in sorted(events, key=lambda x: (x.completed_reps, x.event_id))
        ]
        options.append("Not sure")
        db.add(
            Clarification(
                patient_id=patient_id,
                planned_session_id=planned_session_id,
                question="Which record is right? Multiple uploads with different details arrived for this session.",
                options_json=json.dumps(options),
                status="pending",
                asked_at=now_str,
            )
        )
    db.flush()


def ingest_upload(
    db: Session,
    payload: UploadPayload | dict[str, Any],
    now: datetime,
) -> IngestionResult:
    """Validate, deduplicate, and persist an activity upload into upload_log and activity_events."""
    now_dt = parse_dt(now)
    now_str = format_dt(now_dt)
    rules = load_clinic_rules()
    max_reps = int(rules.get("max_reps", 100))

    if isinstance(payload, dict):
        try:
            parsed = UploadPayload.model_validate(payload)
        except Exception as exc:
            patient_id, _, event_id, p_hash = _safe_hash_from_raw(payload)
            log = _record_upload_log(
                db,
                received_at=now_str,
                patient_id=patient_id or "unknown",
                event_id=event_id or "invalid",
                payload_hash=p_hash,
                outcome="rejected_invalid",
                note=f"Invalid upload payload: {exc}",
            )
            return IngestionResult(
                outcome="rejected_invalid",
                upload_log_id=log.id,
                event_id=event_id or "invalid",
                payload_hash=p_hash,
                message="Invalid upload payload.",
            )
    else:
        parsed = payload

    p_hash = compute_payload_hash(
        parsed.patient_id,
        parsed.planned_session_id,
        parsed.performed_date,
        parsed.completed_reps,
        parsed.equipment_used,
    )

    def _reject(reason: str) -> IngestionResult:
        log = _record_upload_log(
            db,
            received_at=now_str,
            patient_id=parsed.patient_id,
            event_id=parsed.event_id,
            payload_hash=p_hash,
            outcome="rejected_invalid",
            note=reason,
        )
        return IngestionResult(
            outcome="rejected_invalid",
            upload_log_id=log.id,
            event_id=parsed.event_id,
            payload_hash=p_hash,
            message=reason,
        )

    if parsed.completed_reps < 0 or parsed.completed_reps > max_reps:
        return _reject(f"completed_reps must be between 0 and {max_reps}.")

    try:
        perf_date = parse_date(parsed.performed_date)
    except ValueError:
        return _reject("Invalid performed_date format; expected YYYY-MM-DD.")

    if perf_date > now_dt.date():
        return _reject("performed_date cannot be in the future.")

    patient = db.get(Patient, parsed.patient_id)
    if patient is None:
        return _reject(f"Unknown patient '{parsed.patient_id}'.")

    planned = db.get(PlannedSession, parsed.planned_session_id)
    if planned is None or planned.patient_id != parsed.patient_id:
        return _reject(f"Unknown planned session '{parsed.planned_session_id}' for patient '{parsed.patient_id}'.")

    # Dedupe: same event_id OR same payload_hash for this patient
    existing_by_id = db.get(ActivityEvent, parsed.event_id)
    if existing_by_id is not None:
        if existing_by_id.patient_id != parsed.patient_id:
            return _reject(f"event_id '{parsed.event_id}' belongs to another patient.")
        existing_hash = compute_payload_hash(
            existing_by_id.patient_id,
            existing_by_id.planned_session_id,
            existing_by_id.performed_date,
            existing_by_id.completed_reps,
            existing_by_id.equipment_used,
        )
        if existing_hash == p_hash:
            log = _record_upload_log(
                db,
                received_at=now_str,
                patient_id=parsed.patient_id,
                event_id=parsed.event_id,
                payload_hash=p_hash,
                outcome="duplicate_exact",
                note="Exact duplicate event_id and payload. Counted once.",
            )
            return IngestionResult(
                outcome="duplicate_exact",
                upload_log_id=log.id,
                event_id=parsed.event_id,
                payload_hash=p_hash,
                message="Counted once.",
            )
        return _reject(f"event_id '{parsed.event_id}' already exists with different content.")

    existing_events_for_patient = db.scalars(
        select(ActivityEvent).where(ActivityEvent.patient_id == parsed.patient_id)
    ).all()
    for ev in existing_events_for_patient:
        ev_hash = compute_payload_hash(
            ev.patient_id,
            ev.planned_session_id,
            ev.performed_date,
            ev.completed_reps,
            ev.equipment_used,
        )
        if ev_hash == p_hash:
            log = _record_upload_log(
                db,
                received_at=now_str,
                patient_id=parsed.patient_id,
                event_id=parsed.event_id,
                payload_hash=p_hash,
                outcome="duplicate_exact",
                note=f"Duplicate content matching {ev.event_id}. Counted once.",
            )
            return IngestionResult(
                outcome="duplicate_exact",
                upload_log_id=log.id,
                event_id=parsed.event_id,
                payload_hash=p_hash,
                message="Counted once.",
            )

    # Check conflict: same patient + session + performed_date, different content
    same_day_events = [
        ev
        for ev in existing_events_for_patient
        if ev.planned_session_id == parsed.planned_session_id and ev.performed_date == parsed.performed_date
    ]
    is_conflict = len(same_day_events) > 0
    outcome: Literal["accepted", "accepted_conflict"] = "accepted_conflict" if is_conflict else "accepted"
    note = (
        f"Conflicting record for {parsed.planned_session_id} on {parsed.performed_date}."
        if is_conflict
        else "Upload accepted."
    )

    log = _record_upload_log(
        db,
        received_at=now_str,
        patient_id=parsed.patient_id,
        event_id=parsed.event_id,
        payload_hash=p_hash,
        outcome=outcome,
        note=note,
    )
    new_event = ActivityEvent(
        event_id=parsed.event_id,
        patient_id=parsed.patient_id,
        planned_session_id=parsed.planned_session_id,
        performed_date=parsed.performed_date,
        submitted_at=now_str,
        completed_reps=parsed.completed_reps,
        equipment_used=parsed.equipment_used.strip(),
        source=parsed.source,
    )
    db.add(new_event)
    db.flush()

    if is_conflict:
        all_session_events = [
            ev
            for ev in existing_events_for_patient
            if ev.planned_session_id == parsed.planned_session_id
        ] + [new_event]
        _ensure_conflict_flag_and_clarification(
            db,
            patient_id=parsed.patient_id,
            planned_session_id=parsed.planned_session_id,
            events=all_session_events,
            now_str=now_str,
        )
        return IngestionResult(
            outcome="accepted_conflict",
            upload_log_id=log.id,
            event_id=parsed.event_id,
            payload_hash=p_hash,
            message="Conflicting upload recorded for clinician review.",
            conflict_reason=note,
        )

    return IngestionResult(
        outcome="accepted",
        upload_log_id=log.id,
        event_id=parsed.event_id,
        payload_hash=p_hash,
        message="Activity logged.",
    )
