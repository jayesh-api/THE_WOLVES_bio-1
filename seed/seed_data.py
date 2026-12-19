from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import DEFAULT_SIM_NOW, parse_dt, set_sim_now
from app.core.hashing import compute_payload_hash
from app.core.reconciler import reconcile_week
from app.models import (
    ActivityEvent,
    AgentRun,
    AuditLog,
    Clarification,
    ClinicianNote,
    DecisionReport,
    Flag,
    MedicationItem,
    MedicationLog,
    Message,
    Patient,
    PatientReport,
    PlannedSession,
    SessionRecord,
    Setting,
    UploadLog,
    User,
)

WEEK_TEMPLATE = [
    ("2026-12-21", "Exercise A: Gentle range-of-motion set", 10, "mat"),
    ("2026-12-22", "Exercise B: Strength set", 10, "2 kg dumbbell"),
    ("2026-12-23", "Exercise A: Gentle range-of-motion set", 10, "mat"),
    ("2026-12-24", "Exercise B: Strength set", 10, "2 kg dumbbell"),
    ("2026-12-25", "Exercise A: Gentle range-of-motion set", 10, "mat"),
]

SEED_PATIENTS = [
    ("user-meera", "meera", "Meera", "2026-12-28"),
    ("user-arjun", "arjun", "Arjun", "2026-12-28"),
    ("user-sana", "sana", "Sana", "2026-12-28"),
]


def _add_seeded_event(
    db: Session,
    *,
    event_id: str,
    patient_id: str,
    planned_session_id: str,
    performed_date: str,
    submitted_at: str,
    completed_reps: int,
    equipment_used: str,
    source: str = "phone",
) -> None:
    p_hash = compute_payload_hash(
        patient_id=patient_id,
        planned_session_id=planned_session_id,
        performed_date=performed_date,
        completed_reps=completed_reps,
        equipment_used=equipment_used,
    )
    db.add(
        UploadLog(
            received_at=submitted_at,
            patient_id=patient_id,
            event_id=event_id,
            payload_hash=p_hash,
            outcome="accepted",
            note="Seeded activity upload",
        )
    )
    db.add(
        ActivityEvent(
            event_id=event_id,
            patient_id=patient_id,
            planned_session_id=planned_session_id,
            performed_date=performed_date,
            submitted_at=submitted_at,
            completed_reps=completed_reps,
            equipment_used=equipment_used,
            source=source,
        )
    )


DEFAULT_MEDICATIONS = [
    ("Vitamin D3 1000 IU", "1 tablet", "morning", "08:00", "Take with breakfast"),
    ("Calcium + Magnesium", "1 tablet", "afternoon", "13:00", "Take after lunch"),
    ("Omega-3 Capsule", "1 softgel", "evening", "20:00", "Take after dinner"),
    ("Topical Recovery Gel", "Thin layer", "evening", "21:00", "Apply externally as prescribed"),
]


def ensure_medications_seeded(db: Session, patient_id: str | None = None) -> None:
    """Idempotently seed default demo medications & initial today logs if missing."""
    target_ids = [patient_id] if patient_id else [p_id for _, p_id, _, _ in SEED_PATIENTS]
    now = parse_dt(DEFAULT_SIM_NOW)
    today_str = now.date().isoformat()
    created_any = False

    for pid in target_ids:
        existing_count = db.scalar(
            select(func.count()).select_from(MedicationItem).where(MedicationItem.patient_id == pid)
        )
        if existing_count and existing_count > 0:
            continue

        items: list[MedicationItem] = []
        for name, dosage, slot, sched_time, instr in DEFAULT_MEDICATIONS:
            item = MedicationItem(
                patient_id=pid,
                name=name,
                dosage=dosage,
                slot=slot,
                schedule_time=sched_time,
                instructions=instr,
                active=True,
            )
            db.add(item)
            items.append(item)
        db.flush()

        # Seed realistic "taken" & "missed" entries for immediate clarity on first open
        if len(items) >= 2:
            db.add(
                MedicationLog(
                    medication_id=items[0].id,
                    patient_id=pid,
                    scheduled_date=today_str,
                    status="taken",
                    logged_at=f"{today_str}T08:15:00+05:30",
                    note="Taken on schedule",
                )
            )
            db.add(
                MedicationLog(
                    medication_id=items[1].id,
                    patient_id=pid,
                    scheduled_date=today_str,
                    status="missed",
                    logged_at=f"{today_str}T14:00:00+05:30",
                    note="Did not take after lunch",
                )
            )
        created_any = True

    if created_any:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()


def ensure_seeded(db: Session) -> bool:
    """Seed users, patients, weekly plans, clock, and baseline seed events if empty.

    Never runs a sweep on startup; sweeps only run on demand.
    Returns True if data was seeded, False if already present.
    """
    existing = db.scalar(select(func.count()).select_from(User))
    if existing and existing > 0:
        return False

    try:
        db.add(User(id="clinician-rao", role="clinician", display_name="Dr. Rao", patient_id=None))

        for user_id, patient_id, name, appt_date in SEED_PATIENTS:
            db.add(User(id=user_id, role="patient", display_name=name, patient_id=patient_id))
            db.add(Patient(id=patient_id, name=name, clinician_id="clinician-rao", appointment_date=appt_date))

        db.flush()

        for _, patient_id, _, _ in SEED_PATIENTS:
            for sched_date, exercise_name, target_reps, prescribed_eq in WEEK_TEMPLATE:
                db.add(
                    PlannedSession(
                        id=f"{patient_id}-{sched_date}",
                        patient_id=patient_id,
                        scheduled_date=sched_date,
                        exercise_name=exercise_name,
                        target_reps=target_reps,
                        prescribed_equipment=prescribed_eq,
                    )
                )

        set_sim_now(db, DEFAULT_SIM_NOW)

        # Arjun: Mon completed on time; Tue performed Tue, uploaded Wed 09:00 with resistance band.
        _add_seeded_event(
            db,
            event_id="EVT-ARJUN-101",
            patient_id="arjun",
            planned_session_id="arjun-2026-12-21",
            performed_date="2026-12-21",
            submitted_at="2026-12-21T18:00:00+05:30",
            completed_reps=10,
            equipment_used="mat",
        )
        _add_seeded_event(
            db,
            event_id="EVT-ARJUN-102",
            patient_id="arjun",
            planned_session_id="arjun-2026-12-22",
            performed_date="2026-12-22",
            submitted_at="2026-12-23T09:00:00+05:30",
            completed_reps=10,
            equipment_used="resistance band",
        )

        # Sana: Mon completed on time; Tue has no record and no explanation.
        _add_seeded_event(
            db,
            event_id="EVT-SANA-101",
            patient_id="sana",
            planned_session_id="sana-2026-12-21",
            performed_date="2026-12-21",
            submitted_at="2026-12-21T17:30:00+05:30",
            completed_reps=10,
            equipment_used="mat",
        )

        db.flush()

        now = parse_dt(DEFAULT_SIM_NOW)
        for _, patient_id, _, _ in SEED_PATIENTS:
            reconcile_week(patient_id, now, db)

        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    ensure_medications_seeded(db)
    return True


def reset_demo_data(db: Session) -> None:
    """Reset all demo tables to the initial seed state while preserving reference_snapshots."""
    for model in (
        MedicationLog,
        MedicationItem,
        SessionRecord,
        DecisionReport,
        ClinicianNote,
        Flag,
        Message,
        Clarification,
        PatientReport,
        ActivityEvent,
        UploadLog,
        AgentRun,
        AuditLog,
        PlannedSession,
        Patient,
        User,
    ):
        db.execute(delete(model))

    db.execute(delete(Setting).where(Setting.key.like("patient_layout:%")))
    db.execute(delete(Setting).where(Setting.key.like("patient_language:%")))
    db.execute(delete(Setting).where(Setting.key.like("notif_dismissed:%")))
    set_sim_now(db, DEFAULT_SIM_NOW)
    db.commit()
    ensure_seeded(db)
