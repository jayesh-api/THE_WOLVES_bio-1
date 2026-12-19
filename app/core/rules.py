from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import load_clinic_rules
from app.core.clock import parse_dt
from app.core.hashing import short_hash
from app.models import ActivityEvent, Clarification, PatientReport, SessionRecord


@dataclass
class FlagCandidate:
    planned_session_id: str | None
    flag_type: str
    priority: str
    reason: str
    evidence_ids: list[str]
    dedupe_key: str
    observation: str
    evidence_text: str
    decision: str
    action_text: str


@dataclass
class ClarificationCandidate:
    planned_session_id: str
    exercise_name: str
    scheduled_date: str
    hypothesis: str


@dataclass
class AssessmentResult:
    flag_candidates: list[FlagCandidate] = field(default_factory=list)
    clarifications_to_expire: list[Clarification] = field(default_factory=list)
    clarifications_to_create: list[ClarificationCandidate] = field(default_factory=list)
    red_flag_triggered: bool = False
    red_flag_banner: str | None = None
    suppress_reminders_sessions: set[str] = field(default_factory=set)
    gap_hypothesis: str = "unclear"


def detect_gap_hypothesis(records: list[SessionRecord]) -> str:
    """Internal hypothesis for unknown past sessions (never shown to users as fact)."""
    if any(r.timeliness == "late" for r in records):
        return "possible_forgot_to_log"
    if any(r.completion in ("partial", "not_done") for r in records):
        return "possible_skipped"
    return "unclear"


def assess_patient_state(
    db: Session,
    *,
    patient_id: str,
    now: datetime,
    records: list[SessionRecord],
    planned_map: dict[str, Any],
    trigger: str,
) -> AssessmentResult:
    """Apply deterministic clinic rules over reconciled records and immutable evidence."""
    now_dt = parse_dt(now)
    rules_cfg = load_clinic_rules()
    rules = rules_cfg["rules"]
    gap_hours = int(rules_cfg.get("gap_escalation_hours", 24))
    consecutive_target = int(rules["repeated_incomplete"].get("consecutive_count", 2))

    result = AssessmentResult(gap_hypothesis=detect_gap_hypothesis(records))

    events_all = db.scalars(
        select(ActivityEvent).where(ActivityEvent.patient_id == patient_id)
    ).all()
    reports_all = db.scalars(
        select(PatientReport).where(PatientReport.patient_id == patient_id)
    ).all()
    clarifs_all = db.scalars(
        select(Clarification).where(Clarification.patient_id == patient_id)
    ).all()

    for rec in records:
        if rec.concern == "discomfort":
            result.suppress_reminders_sessions.add(rec.planned_session_id)

        sess_events = [e for e in events_all if e.planned_session_id == rec.planned_session_id]
        sess_reports = [r for r in reports_all if r.planned_session_id == rec.planned_session_id]
        sess_clarifs = [c for c in clarifs_all if c.planned_session_id == rec.planned_session_id]

        # 1. Discomfort & Red-flag phrases
        disc_evidence: list[str] = []
        disc_quotes: list[str] = []
        has_red_flag = False
        matched_rf: list[str] = []

        for rep in sorted(sess_reports, key=lambda r: r.id):
            try:
                ext = json.loads(rep.extracted_json)
            except ValueError:
                ext = {}
            if ext.get("red_flag"):
                has_red_flag = True
                matched_rf.extend(ext.get("matched_red_flags", []))
            if ext.get("discomfort") or ext.get("red_flag"):
                disc_evidence.append(f"report:{rep.id}")
                disc_quotes.append(rep.original_text)

            # Plan-change request guardrail
            if ext.get("wants_plan_change"):
                ev_id = [f"report:{rep.id}"]
                dk = f"{patient_id}:{rec.planned_session_id}:plan_change_request:{short_hash(','.join(ev_id))}"
                result.flag_candidates.append(
                    FlagCandidate(
                        planned_session_id=rec.planned_session_id,
                        flag_type="plan_change_request",
                        priority=rules["plan_change_request"]["priority"],
                        reason=f"Patient requested a plan adjustment on {rec.scheduled_date}; planned_sessions unchanged.",
                        evidence_ids=ev_id,
                        dedupe_key=dk,
                        observation=f"Plan modification request detected in report #{rep.id}.",
                        evidence_text=f'Patient report #{rep.id}: "{rep.original_text}"',
                        decision="Flagged medium priority for clinician review. Agent never edits prescribed plan.",
                        action_text="Created plan_change_request flag; left planned_sessions unmodified.",
                    )
                )

        for clarif in sorted(sess_clarifs, key=lambda c: c.id):
            if clarif.status == "answered" and clarif.answer and "discomfort" in clarif.answer.lower():
                disc_evidence.append(f"clarification:{clarif.id}")
                disc_quotes.append(clarif.answer)

        if disc_evidence:
            disc_evidence = sorted(set(disc_evidence))
            dk = f"{patient_id}:{rec.planned_session_id}:discomfort:{short_hash(','.join(disc_evidence))}"
            if has_red_flag:
                result.red_flag_triggered = True
                result.red_flag_banner = rules_cfg.get(
                    "emergency_banner_text",
                    "Please contact your clinic or local emergency services now.",
                )
                reason = (
                    f"Red-flag phrase ({', '.join(sorted(set(matched_rf)))}) and discomfort reported for {rec.scheduled_date}."
                )
                decision = "High-priority immediate escalation with emergency banner; reminders suppressed."
            else:
                reason = f"Discomfort reported for {rec.scheduled_date}."
                decision = "High-priority immediate escalation; reminders suppressed for this session."

            result.flag_candidates.append(
                FlagCandidate(
                    planned_session_id=rec.planned_session_id,
                    flag_type="discomfort",
                    priority=rules["discomfort"]["priority"],
                    reason=reason,
                    evidence_ids=disc_evidence,
                    dedupe_key=dk,
                    observation=f"Discomfort evidence recorded for {rec.scheduled_date} ({rec.completion}).",
                    evidence_text=" | ".join(disc_quotes) if disc_quotes else ", ".join(disc_evidence),
                    decision=decision,
                    action_text="Opened high-priority discomfort flag and notified patient that clinician review is pending.",
                )
            )
            result.suppress_reminders_sessions.add(rec.planned_session_id)

        # 2. Conflict check (multiple distinct events OR source disagreement between events & reports)
        conflict_ev: list[str] = []
        if len(sess_events) > 1:
            sigs = {(e.performed_date, e.completed_reps, e.equipment_used.strip().lower()) for e in sess_events}
            if len(sigs) > 1:
                conflict_ev.extend(f"event:{e.event_id}" for e in sess_events)
        if sess_events and sess_reports:
            plan = planned_map.get(rec.planned_session_id)
            target_reps = plan.target_reps if plan else 10
            ev_comps = {"completed" if e.completed_reps >= target_reps else "partial" for e in sess_events}
            rep_comps = set()
            for r in sess_reports:
                try:
                    c = json.loads(r.extracted_json).get("completion", "unknown")
                except ValueError:
                    c = "unknown"
                if c == "full":
                    rep_comps.add("completed")
                elif c == "partial":
                    rep_comps.add("partial")
                elif c == "none":
                    rep_comps.add("not_done")
            if rep_comps and ev_comps != rep_comps:
                conflict_ev.extend(f"event:{e.event_id}" for e in sess_events)
                conflict_ev.extend(f"report:{r.id}" for r in sess_reports)

        if conflict_ev:
            conflict_ev = sorted(set(conflict_ev))
            dk = f"{patient_id}:{rec.planned_session_id}:conflict:{short_hash(','.join(conflict_ev))}"
            result.flag_candidates.append(
                FlagCandidate(
                    planned_session_id=rec.planned_session_id,
                    flag_type="conflict",
                    priority=rules["conflict"]["priority"],
                    reason=f"Conflicting evidence for {rec.scheduled_date}; showing less complete status.",
                    evidence_ids=conflict_ev,
                    dedupe_key=dk,
                    observation=f"Multiple sources disagree on completion for {rec.scheduled_date}.",
                    evidence_text=f"Evidence IDs: {', '.join(conflict_ev)}",
                    decision="Kept less-complete record and opened medium-priority conflict flag.",
                    action_text="Created conflict flag and ensured one clarification question is active.",
                )
            )

    # 3. Repeated incomplete sessions (2 consecutive partial or not_done)
    ordered_recs = sorted(records, key=lambda r: r.scheduled_date)
    for i in range(len(ordered_recs) - consecutive_target + 1):
        window = ordered_recs[i : i + consecutive_target]
        if all(r.completion in ("partial", "not_done") for r in window):
            sess_ids = [r.planned_session_id for r in window]
            dk = f"{patient_id}:{window[-1].planned_session_id}:repeated_incomplete:{short_hash(','.join(sess_ids))}"
            result.flag_candidates.append(
                FlagCandidate(
                    planned_session_id=window[-1].planned_session_id,
                    flag_type="repeated_incomplete",
                    priority=rules["repeated_incomplete"]["priority"],
                    reason=f"{consecutive_target} consecutive incomplete sessions ({window[0].scheduled_date} to {window[-1].scheduled_date}).",
                    evidence_ids=sess_ids,
                    dedupe_key=dk,
                    observation=f"Consecutive incomplete sessions detected across {window[0].scheduled_date} and {window[-1].scheduled_date}.",
                    evidence_text=f"Sessions: {', '.join(sess_ids)}",
                    decision="Medium-priority flag for repeated incomplete adherence.",
                    action_text="Opened repeated_incomplete flag for clinician review.",
                )
            )

    # 4. Sweep policy: clarifications and 24h unresolved_gap escalation
    if trigger == "sweep":
        for rec in ordered_recs:
            if rec.completion != "unknown" or rec.concern != "none":
                continue

            sess_clarifs = [c for c in clarifs_all if c.planned_session_id == rec.planned_session_id]
            pending_clarifs = [c for c in sess_clarifs if c.status == "pending"]
            answered_not_sure = [
                c
                for c in sess_clarifs
                if c.status == "answered" and c.answer and c.answer.strip().lower() == "not sure"
            ]
            expired_clarifs = [c for c in sess_clarifs if c.status == "expired"]

            for clarif in pending_clarifs:
                asked_dt = parse_dt(clarif.asked_at)
                if now_dt - asked_dt >= timedelta(hours=gap_hours):
                    result.clarifications_to_expire.append(clarif)
                    ev_id = [f"clarification:{clarif.id}"]
                    dk = f"{patient_id}:{rec.planned_session_id}:unresolved_gap:{short_hash(','.join(ev_id))}"
                    result.flag_candidates.append(
                        FlagCandidate(
                            planned_session_id=rec.planned_session_id,
                            flag_type="unresolved_gap",
                            priority=rules["unresolved_gap"]["priority"],
                            reason=f"Gap on {rec.scheduled_date} remained unanswered after {gap_hours} simulated hours.",
                            evidence_ids=ev_id,
                            dedupe_key=dk,
                            observation=f"Session {rec.scheduled_date} still unknown after {gap_hours}h clarification window.",
                            evidence_text=f"Clarification #{clarif.id} asked at {clarif.asked_at} expired unanswered.",
                            decision="Expired clarification and escalated medium-priority unresolved_gap flag. Never auto-marked not_done.",
                            action_text="Expired clarification and opened unresolved_gap flag for clinician.",
                        )
                    )

            for clarif in answered_not_sure:
                asked_dt = parse_dt(clarif.asked_at)
                if now_dt - asked_dt >= timedelta(hours=gap_hours):
                    ev_id = [f"clarification:{clarif.id}"]
                    dk = f"{patient_id}:{rec.planned_session_id}:unresolved_gap:{short_hash(','.join(ev_id))}"
                    result.flag_candidates.append(
                        FlagCandidate(
                            planned_session_id=rec.planned_session_id,
                            flag_type="unresolved_gap",
                            priority=rules["unresolved_gap"]["priority"],
                            reason=f"Patient answered 'Not sure' for {rec.scheduled_date}; gap unresolved after {gap_hours}h.",
                            evidence_ids=ev_id,
                            dedupe_key=dk,
                            observation=f"Clarification #{clarif.id} answered 'Not sure' and window elapsed.",
                            evidence_text=f"Clarification #{clarif.id}: '{clarif.answer}'",
                            decision="Escalated medium-priority unresolved_gap flag; session stays Awaiting clarification.",
                            action_text="Opened unresolved_gap flag for clinician review.",
                        )
                    )

            if not pending_clarifs and not answered_not_sure and not expired_clarifs:
                plan = planned_map.get(rec.planned_session_id)
                result.clarifications_to_create.append(
                    ClarificationCandidate(
                        planned_session_id=rec.planned_session_id,
                        exercise_name=plan.exercise_name if plan else "prescribed exercise",
                        scheduled_date=rec.scheduled_date,
                        hypothesis=result.gap_hypothesis,
                    )
                )

    return result
