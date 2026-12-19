from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import load_clinic_rules
from app.core.clock import parse_date, parse_dt
from app.core.hashing import short_hash
from app.models import (
    ActivityEvent,
    Clarification,
    Flag,
    PatientReport,
    PlannedSession,
    SessionRecord,
    UploadLog,
)

COMPLETION_RANK = {
    "not_done": 0,
    "partial": 1,
    "completed": 2,
}


@dataclass(frozen=True)
class _Candidate:
    completion: str
    pct: int | None
    source: str
    performed_date: str | None
    submitted_at: str | None
    equipment_used: str | None
    sort_key: tuple


def _candidate_rank(c: _Candidate) -> tuple[int, int, tuple]:
    base = COMPLETION_RANK[c.completion]
    if c.completion == "partial":
        pct_val = c.pct if c.pct is not None else 50
    elif c.completion == "completed":
        pct_val = 100
    else:
        pct_val = 0
    return (base, pct_val, c.sort_key)


def _derive_timeliness(performed_date: str | None, submitted_at: str | None) -> str | None:
    if not performed_date or not submitted_at:
        return None
    perf_d = parse_date(performed_date)
    sub_d = parse_dt(submitted_at).date()
    return "late" if sub_d > perf_d else "on_time"


def _pick_equipment(
    candidates: list[_Candidate],
    events: list[ActivityEvent],
    reports: list[tuple[PatientReport, dict[str, Any]]],
    prescribed: str,
) -> tuple[str | None, bool]:
    """Select equipment deterministically regardless of arrival order."""
    raw_values: list[str] = []
    for e in events:
        if e.equipment_used and e.equipment_used.strip():
            raw_values.append(e.equipment_used.strip())
    for _, ext in reports:
        eq = ext.get("equipment")
        if isinstance(eq, str) and eq.strip():
            raw_values.append(eq.strip())

    if not raw_values:
        return None, False

    prescribed_norm = prescribed.strip().lower()
    deviations = sorted({v for v in raw_values if v.lower() != prescribed_norm}, key=lambda s: s.lower())
    if deviations:
        return deviations[0], True
    return sorted(set(raw_values), key=lambda s: s.lower())[0], False


def _clarification_to_candidate(clarif: Clarification, scheduled_date: str) -> tuple[_Candidate | None, bool]:
    ans = (clarif.answer or "").strip().lower()
    if not ans or "superseded" in ans or "resolved by" in ans:
        return None, False
    if "forgot to log" in ans or ans.startswith("i did it"):
        return (
            _Candidate(
                completion="completed",
                pct=None,
                source="clarification",
                performed_date=scheduled_date,
                submitted_at=clarif.answered_at,
                equipment_used=None,
                sort_key=(2, clarif.answered_at or "", clarif.id),
            ),
            False,
        )
    if "stopped because of discomfort" in ans or "discomfort" in ans:
        return (
            _Candidate(
                completion="partial",
                pct=None,
                source="clarification",
                performed_date=scheduled_date,
                submitted_at=clarif.answered_at,
                equipment_used=None,
                sort_key=(2, clarif.answered_at or "", clarif.id),
            ),
            True,
        )
    if "did part" in ans or "part of it" in ans:
        return (
            _Candidate(
                completion="partial",
                pct=None,
                source="clarification",
                performed_date=scheduled_date,
                submitted_at=clarif.answered_at,
                equipment_used=None,
                sort_key=(2, clarif.answered_at or "", clarif.id),
            ),
            False,
        )
    if "did not do" in ans or "didn't do" in ans:
        return (
            _Candidate(
                completion="not_done",
                pct=None,
                source="clarification",
                performed_date=None,
                submitted_at=None,
                equipment_used=None,
                sort_key=(2, clarif.answered_at or "", clarif.id),
            ),
            False,
        )
    return None, False


def _reconcile_one_session(
    *,
    patient_id: str,
    planned: PlannedSession,
    events: list[ActivityEvent],
    reports: list[PatientReport],
    clarifications: list[Clarification],
    session_flags: list[Flag],
    now_dt: datetime,
    day_end_hour: int,
) -> SessionRecord:
    events_sorted = sorted(
        events,
        key=lambda e: (e.performed_date, e.completed_reps, e.equipment_used.strip().lower(), e.event_id),
    )
    parsed_reports: list[tuple[PatientReport, dict[str, Any]]] = []
    for rep in sorted(reports, key=lambda r: (r.reported_at, r.id)):
        try:
            ext = json.loads(rep.extracted_json)
            if not isinstance(ext, dict):
                ext = {}
        except ValueError:
            ext = {}
        parsed_reports.append((rep, ext))

    candidates: list[_Candidate] = []
    for e in events_sorted:
        if e.completed_reps >= planned.target_reps:
            comp = "completed"
            pct = 100
        else:
            comp = "partial"
            pct = round((e.completed_reps / max(planned.target_reps, 1)) * 100)
        candidates.append(
            _Candidate(
                completion=comp,
                pct=pct,
                source="event",
                performed_date=e.performed_date,
                submitted_at=e.submitted_at,
                equipment_used=e.equipment_used,
                sort_key=(0, e.performed_date, e.completed_reps, e.event_id),
            )
        )

    discomfort_evidence_ids: list[str] = []
    for rep, ext in parsed_reports:
        has_disc = bool(ext.get("discomfort") or ext.get("red_flag"))
        if has_disc:
            discomfort_evidence_ids.append(f"report:{rep.id}")

        rep_comp = ext.get("completion", "unknown")
        perf_d = ext.get("performed_date") or planned.scheduled_date
        if rep_comp == "full":
            candidates.append(
                _Candidate(
                    completion="completed",
                    pct=int(ext["pct"]) if ext.get("pct") is not None else 100,
                    source="report",
                    performed_date=perf_d,
                    submitted_at=rep.reported_at,
                    equipment_used=ext.get("equipment"),
                    sort_key=(1, perf_d, rep.reported_at, rep.id),
                )
            )
        elif rep_comp == "partial":
            pct_val = ext.get("pct")
            if pct_val is None and ext.get("reps") is not None:
                pct_val = round((int(ext["reps"]) / max(planned.target_reps, 1)) * 100)
            candidates.append(
                _Candidate(
                    completion="partial",
                    pct=int(pct_val) if pct_val is not None else None,
                    source="report",
                    performed_date=perf_d,
                    submitted_at=rep.reported_at,
                    equipment_used=ext.get("equipment"),
                    sort_key=(1, perf_d, rep.reported_at, rep.id),
                )
            )
        elif rep_comp == "none":
            candidates.append(
                _Candidate(
                    completion="not_done",
                    pct=None,
                    source="report",
                    performed_date=None,
                    submitted_at=None,
                    equipment_used=ext.get("equipment"),
                    sort_key=(1, rep.reported_at, rep.id),
                )
            )

    clarif_candidates: list[_Candidate] = []
    for clarif in sorted(clarifications, key=lambda c: c.id):
        if clarif.status != "answered":
            continue
        cand, clarif_disc = _clarification_to_candidate(clarif, planned.scheduled_date)
        if clarif_disc:
            discomfort_evidence_ids.append(f"clarification:{clarif.id}")
        if cand is not None:
            clarif_candidates.append(cand)

    # Rule 1: Clarification answers apply only when no event or report covers the session.
    active_candidates = candidates if candidates else clarif_candidates

    evidence_ids = sorted(
        [f"event:{e.event_id}" for e in events_sorted]
        + [f"report:{r.id}" for r, _ in parsed_reports]
        + [f"clarification:{c.id}" for c in clarifications if c.status == "answered"]
    )

    has_conflict = False
    if len(events_sorted) > 1:
        unique_event_signatures = {
            (e.performed_date, e.completed_reps, e.equipment_used.strip().lower())
            for e in events_sorted
        }
        if len(unique_event_signatures) > 1:
            has_conflict = True
    if len(candidates) > 1:
        claim_set = {(c.completion, c.pct if c.completion == "partial" else None) for c in candidates}
        if len(claim_set) > 1:
            has_conflict = True

    if active_candidates:
        chosen = min(active_candidates, key=_candidate_rank)
        completion = chosen.completion
        completion_pct = chosen.pct
        completion_source = chosen.source
        performed_date = chosen.performed_date
        submitted_at = chosen.submitted_at
        timeliness = _derive_timeliness(performed_date, submitted_at)
    else:
        sched_d = parse_date(planned.scheduled_date)
        today_d = now_dt.date()
        if sched_d > today_d:
            completion = "upcoming"
        elif sched_d == today_d and now_dt.time() < time(day_end_hour, 0):
            completion = "due_today"
        else:
            completion = "unknown"
        completion_pct = None
        completion_source = None
        performed_date = None
        submitted_at = None
        timeliness = None

    equipment_used, equipment_deviation = _pick_equipment(
        active_candidates, events_sorted, parsed_reports, planned.prescribed_equipment
    )

    discomfort_evidence_ids = sorted(set(discomfort_evidence_ids))
    concern = "discomfort" if discomfort_evidence_ids else "none"

    # Determine review status without ever reopening reviewed flags
    has_open_flag = any(f.status == "open" for f in session_flags)
    has_reviewed_flag = any(f.status == "reviewed" for f in session_flags)

    review = "none"
    if has_open_flag:
        review = "open"
    else:
        unreviewed_discomfort = False
        if discomfort_evidence_ids:
            disc_key = f"{patient_id}:{planned.id}:discomfort:{short_hash(','.join(discomfort_evidence_ids))}"
            matching_disc = [
                f for f in session_flags if f.type == "discomfort" and f.dedupe_key == disc_key and f.status == "reviewed"
            ]
            if not matching_disc:
                unreviewed_discomfort = True

        unreviewed_conflict = False
        if has_conflict:
            conflict_ev = sorted([f"event:{e.event_id}" for e in events_sorted] + [f"report:{r.id}" for r, _ in parsed_reports])
            conf_key = f"{patient_id}:{planned.id}:conflict:{short_hash(','.join(conflict_ev))}"
            matching_conf = [
                f for f in session_flags if f.type == "conflict" and f.dedupe_key == conf_key and f.status == "reviewed"
            ]
            if not matching_conf:
                unreviewed_conflict = True

        if unreviewed_discomfort or unreviewed_conflict:
            review = "open"
        elif has_reviewed_flag:
            review = "reviewed"

    return SessionRecord(
        patient_id=patient_id,
        planned_session_id=planned.id,
        scheduled_date=planned.scheduled_date,
        completion=completion,
        timeliness=timeliness,
        concern=concern,
        review=review,
        completion_pct=completion_pct,
        completion_source=completion_source,
        performed_date=performed_date,
        submitted_at=submitted_at,
        equipment_used=equipment_used,
        equipment_deviation=equipment_deviation,
        evidence_ids_json=json.dumps(evidence_ids),
    )


def reconcile_week(patient_id: str, now: datetime, db: Session) -> list[SessionRecord]:
    """Pure reconciler: rebuilds session_records for patient_id from immutable inputs and reviewed flags."""
    now_dt = parse_dt(now)
    rules = load_clinic_rules()
    day_end_hour = int(rules.get("day_end_hour", 22))

    planned_list = db.scalars(
        select(PlannedSession)
        .where(PlannedSession.patient_id == patient_id)
        .order_by(PlannedSession.scheduled_date)
    ).all()

    events_all = db.scalars(
        select(ActivityEvent).where(ActivityEvent.patient_id == patient_id)
    ).all()
    reports_all = db.scalars(
        select(PatientReport).where(PatientReport.patient_id == patient_id)
    ).all()
    clarifs_all = db.scalars(
        select(Clarification).where(Clarification.patient_id == patient_id)
    ).all()
    flags_all = db.scalars(
        select(Flag).where(Flag.patient_id == patient_id)
    ).all()

    db.execute(delete(SessionRecord).where(SessionRecord.patient_id == patient_id))
    db.flush()

    rebuilt: list[SessionRecord] = []
    for planned in planned_list:
        rec = _reconcile_one_session(
            patient_id=patient_id,
            planned=planned,
            events=[e for e in events_all if e.planned_session_id == planned.id],
            reports=[r for r in reports_all if r.planned_session_id == planned.id],
            clarifications=[c for c in clarifs_all if c.planned_session_id == planned.id],
            session_flags=[f for f in flags_all if f.planned_session_id == planned.id],
            now_dt=now_dt,
            day_end_hour=day_end_hour,
        )
        db.add(rec)
        rebuilt.append(rec)

    db.flush()
    return rebuilt


def compute_patient_summary(patient_id: str, db: Session) -> dict[str, int]:
    """Compute adherence & review summary counts using pandas over reconciled session_records."""
    records = db.scalars(
        select(SessionRecord).where(SessionRecord.patient_id == patient_id)
    ).all()

    df = pd.DataFrame(
        [
            {
                "planned_session_id": r.planned_session_id,
                "completion": r.completion,
                "concern": r.concern,
                "review": r.review,
            }
            for r in records
        ]
    )

    if df.empty:
        counts = {
            "completed": 0,
            "partial": 0,
            "not_done": 0,
            "unknown": 0,
            "due_today": 0,
            "upcoming": 0,
            "discomfort": 0,
        }
    else:
        comp_counts = df["completion"].value_counts().to_dict()
        counts = {
            "completed": int(comp_counts.get("completed", 0)),
            "partial": int(comp_counts.get("partial", 0)),
            "not_done": int(comp_counts.get("not_done", 0)),
            "unknown": int(comp_counts.get("unknown", 0)),
            "due_today": int(comp_counts.get("due_today", 0)),
            "upcoming": int(comp_counts.get("upcoming", 0)),
            "discomfort": int((df["concern"] == "discomfort").sum()),
        }

    upload_outcomes = db.scalars(
        select(UploadLog.outcome).where(UploadLog.patient_id == patient_id)
    ).all()
    duplicates_ignored = sum(1 for o in upload_outcomes if o == "duplicate_exact")

    open_flags = db.scalars(
        select(Flag).where(Flag.patient_id == patient_id, Flag.status == "open")
    ).all()
    open_flag_sessions = {f.planned_session_id for f in open_flags if f.planned_session_id}
    unflagged_open = sum(
        1 for r in records if r.review == "open" and r.planned_session_id not in open_flag_sessions
    )
    needs_review = len(open_flags) + unflagged_open

    total = len(records)
    completion_rate_pct = round((counts["completed"] / total) * 100) if total > 0 else 0

    return {
        **counts,
        "duplicates_ignored": duplicates_ignored,
        "needs_review": needs_review,
        "total_sessions": total,
        "completion_rate_pct": completion_rate_pct,
    }


def _shared_week_rows(patient_id: str, db: Session) -> list[dict[str, Any]]:
    planned_map = {
        p.id: p
        for p in db.scalars(
            select(PlannedSession).where(PlannedSession.patient_id == patient_id)
        ).all()
    }
    records = db.scalars(
        select(SessionRecord)
        .where(SessionRecord.patient_id == patient_id)
        .order_by(SessionRecord.scheduled_date)
    ).all()

    rows: list[dict[str, Any]] = []
    for rec in records:
        plan = planned_map.get(rec.planned_session_id)
        rows.append(
            {
                "planned_session_id": rec.planned_session_id,
                "patient_id": rec.patient_id,
                "scheduled_date": rec.scheduled_date,
                "exercise_name": plan.exercise_name if plan else "",
                "target_reps": plan.target_reps if plan else 0,
                "prescribed_equipment": plan.prescribed_equipment if plan else "",
                "completion": rec.completion,
                "completion_label": "Awaiting clarification" if rec.completion == "unknown" else rec.completion.replace("_", " ").title(),
                "timeliness": rec.timeliness,
                "concern": rec.concern,
                "review": rec.review,
                "completion_pct": rec.completion_pct,
                "completion_source": rec.completion_source,
                "performed_date": rec.performed_date,
                "submitted_at": rec.submitted_at,
                "equipment_used": rec.equipment_used,
                "equipment_deviation": rec.equipment_deviation,
                "evidence_ids": json.loads(rec.evidence_ids_json),
            }
        )
    return rows


def get_patient_week_view(patient_id: str, db: Session) -> list[dict[str, Any]]:
    """Shared reconciled session list for the patient view."""
    return _shared_week_rows(patient_id, db)


def get_clinician_patient_week(patient_id: str, db: Session) -> list[dict[str, Any]]:
    """Shared reconciled session list for the clinician view (identical underlying records)."""
    return _shared_week_rows(patient_id, db)
