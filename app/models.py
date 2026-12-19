from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # patient | clinician
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    patient_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    clinician_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False)
    appointment_date: Mapped[str] = mapped_column(String(16), nullable=False)


class PlannedSession(Base):
    __tablename__ = "planned_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    scheduled_date: Mapped[str] = mapped_column(String(16), nullable=False)
    exercise_name: Mapped[str] = mapped_column(String(256), nullable=False)
    target_reps: Mapped[int] = mapped_column(Integer, nullable=False)
    prescribed_equipment: Mapped[str] = mapped_column(String(128), nullable=False)


class UploadLog(Base):
    __tablename__ = "upload_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    received_at: Mapped[str] = mapped_column(String(64), nullable=False)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # accepted | duplicate_exact | accepted_conflict | rejected_invalid
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    planned_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("planned_sessions.id"), nullable=False, index=True
    )
    performed_date: Mapped[str] = mapped_column(String(16), nullable=False)
    submitted_at: Mapped[str] = mapped_column(String(64), nullable=False)
    completed_reps: Mapped[int] = mapped_column(Integer, nullable=False)
    equipment_used: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="phone")


class PatientReport(Base):
    __tablename__ = "patient_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    planned_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("planned_sessions.id"), nullable=False, index=True
    )
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    reported_at: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_json: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(16), nullable=False)  # llm | rules


class Clarification(Base):
    __tablename__ = "clarifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    planned_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("planned_sessions.id"), nullable=False, index=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")  # pending | answered | expired
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    asked_at: Mapped[str] = mapped_column(String(64), nullable=False)
    answered_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # clarification | reminder | info | escalation_notice | clinician_request
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class Flag(Base):
    __tablename__ = "flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    planned_session_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("planned_sessions.id"), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # discomfort | unresolved_gap | conflict | repeated_incomplete | plan_change_request
    priority: Mapped[str] = mapped_column(String(16), nullable=False)  # high | medium | low
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")  # open | reviewed
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ClinicianNote(Base):
    __tablename__ = "clinician_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flag_id: Mapped[int] = mapped_column(Integer, ForeignKey("flags.id"), nullable=False, index=True)
    clinician_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False)  # upload | report | answer | sweep | sources
    started_at: Mapped[str] = mapped_column(String(64), nullable=False)
    node_path_json: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_json: Mapped[str] = mapped_column(Text, nullable=False)


class DecisionReport(Base):
    __tablename__ = "decision_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flag_id: Mapped[int] = mapped_column(Integer, ForeignKey("flags.id"), nullable=False, index=True)
    agent_run_id: Mapped[int] = mapped_column(Integer, ForeignKey("agent_runs.id"), nullable=False)
    observation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    treatment_change: Mapped[str] = mapped_column(String(64), nullable=False, default="None")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(32), nullable=False)  # agent | patient | clinician | system
    patient_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    ref_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class ReferenceSnapshot(Base):
    __tablename__ = "reference_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | failed
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    olostep_scrape_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    content_chars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    credits_consumed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retrieved_at: Mapped[str] = mapped_column(String(64), nullable=False)


class SessionRecord(Base):
    __tablename__ = "session_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    planned_session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("planned_sessions.id"), nullable=False, unique=True
    )
    scheduled_date: Mapped[str] = mapped_column(String(16), nullable=False)
    completion: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # completed | partial | not_done | unknown | due_today | upcoming
    timeliness: Mapped[str | None] = mapped_column(String(16), nullable=True)  # on_time | late | None
    concern: Mapped[str] = mapped_column(String(32), nullable=False, default="none")  # none | discomfort
    review: Mapped[str] = mapped_column(String(16), nullable=False, default="none")  # none | open | reviewed
    completion_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_source: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )  # event | report | clarification | None
    performed_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    submitted_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    equipment_used: Mapped[str | None] = mapped_column(String(128), nullable=True)
    equipment_deviation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")


class MedicationItem(Base):
    __tablename__ = "medication_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    dosage: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    slot: Mapped[str] = mapped_column(String(32), nullable=False, default="morning")  # morning | afternoon | evening
    schedule_time: Mapped[str] = mapped_column(String(16), nullable=False, default="08:00")
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class MedicationLog(Base):
    __tablename__ = "medication_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    medication_id: Mapped[int] = mapped_column(Integer, ForeignKey("medication_items.id"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(String(64), ForeignKey("patients.id"), nullable=False, index=True)
    scheduled_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # taken | missed
    logged_at: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
