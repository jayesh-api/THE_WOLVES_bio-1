from __future__ import annotations

import json
from datetime import datetime
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import load_clinic_rules
from app.core.clock import format_dt, parse_date, parse_dt
from app.core.ingestion import UploadPayload, compute_payload_hash, ingest_upload
from app.core.interpreter import (
    LLMClient,
    interpret_report,
    word_clarification_question,
    write_clinician_summary,
)
from app.core.reconciler import compute_patient_summary, reconcile_week
from app.core.rules import AssessmentResult, assess_patient_state
from app.models import (
    ActivityEvent,
    AgentRun,
    AuditLog,
    Clarification,
    DecisionReport,
    Flag,
    Message,
    Patient,
    PatientReport,
    PlannedSession,
)


class AgentState(TypedDict, total=False):
    trigger: str
    patient_id: str
    now_str: str
    planned_session_id: str | None
    payload: dict[str, Any] | None
    original_text: str | None
    performed_date: str | None
    equipment_used: str | None
    clarification_id: int | None
    answer: str | None
    rejected: bool
    duplicate_exact: bool
    error: str | None
    message: str | None
    upload_outcome: str | None
    extraction: dict[str, Any] | None
    extraction_method: str | None
    report_id: int | None
    red_flag: bool
    banner: str | None
    flag_ids: list[int]
    actions_taken: int
    summary: str
    agent_run_id: int | None
    node_path: list[str]
    assessment: AssessmentResult | None


def _close_pending_gap_clarifications(
    db: Session,
    *,
    patient_id: str,
    planned_session_id: str,
    now_str: str,
    reason: str,
) -> int:
    pending = db.scalars(
        select(Clarification).where(
            Clarification.patient_id == patient_id,
            Clarification.planned_session_id == planned_session_id,
            Clarification.status == "pending",
        )
    ).all()
    closed = 0
    for c in pending:
        if "Which record is right?" not in c.question:
            c.status = "answered"
            c.answer = reason
            c.answered_at = now_str
            closed += 1
    return closed


def _build_graph(db: Session, llm_client: LLMClient | None = None):
    rules_cfg = load_clinic_rules()

    def validate_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "validate"]
        trigger = state["trigger"]
        patient_id = state["patient_id"]
        now_dt = parse_dt(state["now_str"])

        patient = db.get(Patient, patient_id)
        if patient is None:
            return {
                "node_path": path,
                "rejected": True,
                "error": f"Unknown patient '{patient_id}'.",
            }

        if trigger == "upload":
            raw_payload = state.get("payload") or {}
            try:
                parsed = UploadPayload.model_validate(raw_payload)
                perf_d = parse_date(parsed.performed_date)
                max_reps = int(rules_cfg.get("max_reps", 100))
                planned = db.get(PlannedSession, parsed.planned_session_id)
                if (
                    parsed.completed_reps < 0
                    or parsed.completed_reps > max_reps
                    or perf_d > now_dt.date()
                    or planned is None
                    or planned.patient_id != parsed.patient_id
                ):
                    res = ingest_upload(db, raw_payload, now_dt)
                    return {
                        "node_path": path,
                        "rejected": True,
                        "upload_outcome": res.outcome,
                        "error": res.message,
                        "message": res.message,
                    }
            except Exception:
                res = ingest_upload(db, raw_payload, now_dt)
                return {
                    "node_path": path,
                    "rejected": True,
                    "upload_outcome": res.outcome,
                    "error": res.message,
                    "message": res.message,
                }

        elif trigger == "report":
            text = (state.get("original_text") or "").strip()
            max_chars = int(rules_cfg.get("max_report_chars", 1000))
            if not text or len(state.get("original_text") or "") > max_chars:
                return {
                    "node_path": path,
                    "rejected": True,
                    "error": f"Report text must be between 1 and {max_chars} characters.",
                }
            sess_id = state.get("planned_session_id")
            planned = db.get(PlannedSession, sess_id) if sess_id else None
            if planned is None or planned.patient_id != patient_id:
                return {
                    "node_path": path,
                    "rejected": True,
                    "error": f"Unknown planned session '{sess_id}' for patient '{patient_id}'.",
                }
            if state.get("performed_date"):
                try:
                    perf_d = parse_date(state["performed_date"])
                    if perf_d > now_dt.date():
                        return {
                            "node_path": path,
                            "rejected": True,
                            "error": "performed_date cannot be in the future.",
                        }
                except ValueError:
                    return {
                        "node_path": path,
                        "rejected": True,
                        "error": "Invalid performed_date format.",
                    }

        elif trigger == "answer":
            clarif_id = state.get("clarification_id")
            clarif = db.get(Clarification, clarif_id) if clarif_id is not None else None
            if clarif is None or clarif.patient_id != patient_id:
                return {
                    "node_path": path,
                    "rejected": True,
                    "error": "Clarification not found.",
                }
            if not (state.get("answer") or "").strip():
                return {
                    "node_path": path,
                    "rejected": True,
                    "error": "Answer cannot be empty.",
                }

        return {"node_path": path, "rejected": False}

    def dedupe_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "dedupe"]
        if state["trigger"] != "upload":
            return {"node_path": path, "duplicate_exact": False}

        raw_payload = state.get("payload") or {}
        parsed = UploadPayload.model_validate(raw_payload)
        now_dt = parse_dt(state["now_str"])
        p_hash = compute_payload_hash(
            parsed.patient_id,
            parsed.planned_session_id,
            parsed.performed_date,
            parsed.completed_reps,
            parsed.equipment_used,
        )

        existing_by_id = db.get(ActivityEvent, parsed.event_id)
        is_dup = False
        if existing_by_id is not None and existing_by_id.patient_id == parsed.patient_id:
            ev_hash = compute_payload_hash(
                existing_by_id.patient_id,
                existing_by_id.planned_session_id,
                existing_by_id.performed_date,
                existing_by_id.completed_reps,
                existing_by_id.equipment_used,
            )
            if ev_hash == p_hash:
                is_dup = True
        else:
            existing_events = db.scalars(
                select(ActivityEvent).where(ActivityEvent.patient_id == parsed.patient_id)
            ).all()
            for ev in existing_events:
                ev_hash = compute_payload_hash(
                    ev.patient_id,
                    ev.planned_session_id,
                    ev.performed_date,
                    ev.completed_reps,
                    ev.equipment_used,
                )
                if ev_hash == p_hash:
                    is_dup = True
                    break

        if is_dup:
            res = ingest_upload(db, parsed, now_dt)
            return {
                "node_path": path,
                "duplicate_exact": True,
                "upload_outcome": res.outcome,
                "message": res.message,
            }

        return {"node_path": path, "duplicate_exact": False}

    def interpret_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "interpret"]
        now_dt = parse_dt(state["now_str"])
        planned = db.get(PlannedSession, state["planned_session_id"])
        extraction, method = interpret_report(
            text=state["original_text"] or "",
            target_reps=planned.target_reps if planned else 10,
            scheduled_date=planned.scheduled_date if planned else now_dt.date().isoformat(),
            now=now_dt,
            explicit_performed_date=state.get("performed_date"),
            explicit_equipment=state.get("equipment_used"),
            llm_client=llm_client,
        )
        return {
            "node_path": path,
            "extraction": extraction.model_dump(),
            "extraction_method": method,
            "red_flag": extraction.red_flag,
            "banner": rules_cfg.get("emergency_banner_text") if extraction.red_flag else None,
        }

    def persist_inputs_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "persist_inputs"]
        now_dt = parse_dt(state["now_str"])
        now_str = state["now_str"]
        trigger = state["trigger"]
        patient_id = state["patient_id"]

        run = AgentRun(
            trigger=trigger,
            started_at=now_str,
            node_path_json="[]",
            outcome_json="{}",
        )
        db.add(run)
        db.flush()

        updates: AgentState = {
            "node_path": path,
            "agent_run_id": run.id,
            "actions_taken": 0,
        }

        if trigger == "upload":
            parsed = UploadPayload.model_validate(state["payload"])
            res = ingest_upload(db, parsed, now_dt)
            closed = _close_pending_gap_clarifications(
                db,
                patient_id=patient_id,
                planned_session_id=parsed.planned_session_id,
                now_str=now_str,
                reason=f"Resolved by uploaded activity {parsed.event_id}",
            )
            updates["upload_outcome"] = res.outcome
            updates["message"] = res.message
            updates["actions_taken"] = 1 + closed

        elif trigger == "report":
            report = PatientReport(
                patient_id=patient_id,
                planned_session_id=state["planned_session_id"],
                original_text=state["original_text"],
                reported_at=now_str,
                extracted_json=json.dumps(state["extraction"]),
                extraction_method=state["extraction_method"] or "rules",
            )
            db.add(report)
            db.flush()
            closed = _close_pending_gap_clarifications(
                db,
                patient_id=patient_id,
                planned_session_id=state["planned_session_id"],
                now_str=now_str,
                reason=f"Resolved by patient report #{report.id}",
            )
            updates["report_id"] = report.id
            updates["message"] = "Report recorded."
            updates["actions_taken"] = 1 + closed

        elif trigger == "answer":
            clarif = db.get(Clarification, state["clarification_id"])
            clarif.status = "answered"
            clarif.answer = (state["answer"] or "").strip()
            clarif.answered_at = now_str
            db.flush()
            updates["message"] = "Clarification recorded."
            updates["actions_taken"] = 1

        return updates

    def reconcile_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "reconcile"]
        now_dt = parse_dt(state["now_str"])
        reconcile_week(state["patient_id"], now_dt, db)
        return {"node_path": path}

    def assess_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "assess"]
        now_dt = parse_dt(state["now_str"])
        patient_id = state["patient_id"]
        records = reconcile_week(patient_id, now_dt, db)
        planned_map = {
            p.id: p
            for p in db.scalars(
                select(PlannedSession).where(PlannedSession.patient_id == patient_id)
            ).all()
        }
        assessment = assess_patient_state(
            db,
            patient_id=patient_id,
            now=now_dt,
            records=records,
            planned_map=planned_map,
            trigger=state["trigger"],
        )
        return {
            "node_path": path,
            "assessment": assessment,
            "red_flag": bool(state.get("red_flag") or assessment.red_flag_triggered),
            "banner": state.get("banner") or assessment.red_flag_banner,
        }

    def act_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "act"]
        now_dt = parse_dt(state["now_str"])
        now_str = state["now_str"]
        patient_id = state["patient_id"]
        assessment: AssessmentResult = state["assessment"]
        actions_taken = int(state.get("actions_taken", 0))
        run_id = state.get("agent_run_id")

        if run_id is None:
            run = AgentRun(trigger=state["trigger"], started_at=now_str, node_path_json="[]", outcome_json="{}")
            db.add(run)
            db.flush()
            run_id = run.id

        # 1. Expire overdue clarifications
        for clarif in assessment.clarifications_to_expire:
            if clarif.status == "pending":
                clarif.status = "expired"
                actions_taken += 1

        # 2. Create flags & decision reports idempotently
        created_or_matched_flag_ids: list[int] = []
        for cand in assessment.flag_candidates:
            flag = db.scalar(select(Flag).where(Flag.dedupe_key == cand.dedupe_key))
            is_new_flag = False
            if flag is None:
                flag = Flag(
                    patient_id=patient_id,
                    planned_session_id=cand.planned_session_id,
                    type=cand.flag_type,
                    priority=cand.priority,
                    status="open",
                    reason=cand.reason,
                    evidence_json=json.dumps(cand.evidence_ids),
                    dedupe_key=cand.dedupe_key,
                    created_at=now_str,
                )
                db.add(flag)
                db.flush()
                is_new_flag = True
                actions_taken += 1

            created_or_matched_flag_ids.append(flag.id)

            existing_dr = db.scalar(select(DecisionReport).where(DecisionReport.flag_id == flag.id))
            if existing_dr is None:
                db.add(
                    DecisionReport(
                        flag_id=flag.id,
                        agent_run_id=run_id,
                        observation=cand.observation,
                        evidence=cand.evidence_text,
                        decision=cand.decision,
                        action=cand.action_text,
                        treatment_change="None",
                    )
                )
                actions_taken += 1

            if is_new_flag and cand.flag_type == "discomfort":
                notice = (
                    f"{assessment.red_flag_banner} Your concern was sent to your clinician. Review is pending."
                    if assessment.red_flag_triggered and assessment.red_flag_banner
                    else "Your discomfort report was sent to your clinician. Review is pending."
                )
                db.add(
                    Message(
                        patient_id=patient_id,
                        kind="escalation_notice",
                        body=notice,
                        created_at=now_str,
                    )
                )
                actions_taken += 1

        # 3. Create sweep clarifications (at most 1 per session, max 1 clarification message per day)
        today_d = now_dt.date()
        existing_today_msgs = [
            m
            for m in db.scalars(
                select(Message).where(
                    Message.patient_id == patient_id,
                    Message.kind.in_(("clarification", "reminder")),
                )
            ).all()
            if parse_dt(m.created_at).date() == today_d
        ]
        sent_msg_today = len(existing_today_msgs) > 0
        max_per_day = int(rules_cfg.get("max_reminders_per_patient_per_day", 1))
        clarif_options = rules_cfg.get("clarification_options", [])

        for c_cand in assessment.clarifications_to_create:
            existing_c = db.scalar(
                select(Clarification).where(
                    Clarification.patient_id == patient_id,
                    Clarification.planned_session_id == c_cand.planned_session_id,
                )
            )
            if existing_c is not None:
                continue

            question = word_clarification_question(
                c_cand.exercise_name,
                c_cand.scheduled_date,
                c_cand.hypothesis,
                llm_client=llm_client,
            )
            db.add(
                Clarification(
                    patient_id=patient_id,
                    planned_session_id=c_cand.planned_session_id,
                    question=question,
                    options_json=json.dumps(clarif_options),
                    status="pending",
                    asked_at=now_str,
                )
            )
            actions_taken += 1

            if not sent_msg_today and max_per_day >= 1:
                db.add(
                    Message(
                        patient_id=patient_id,
                        kind="clarification",
                        body=question,
                        created_at=now_str,
                    )
                )
                sent_msg_today = True
                actions_taken += 1

        db.flush()
        return {
            "node_path": path,
            "agent_run_id": run_id,
            "flag_ids": created_or_matched_flag_ids,
            "actions_taken": actions_taken,
        }

    def summarise_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "summarise"]
        patient = db.get(Patient, state["patient_id"])
        summary_counts = compute_patient_summary(state["patient_id"], db)
        open_flags = db.scalars(
            select(Flag).where(Flag.patient_id == state["patient_id"], Flag.status == "open")
        ).all()
        summary_text = write_clinician_summary(
            patient.name if patient else state["patient_id"],
            summary_counts,
            [f.reason for f in open_flags],
            llm_client=llm_client,
        )
        return {"node_path": path, "summary": summary_text}

    def finish_node(state: AgentState) -> AgentState:
        path = [*state.get("node_path", []), "finish"]
        now_dt = parse_dt(state["now_str"])
        now_str = state["now_str"]
        patient_id = state["patient_id"]
        trigger = state["trigger"]
        actions_taken = int(state.get("actions_taken", 0))

        if not state.get("rejected") and not state.get("duplicate_exact"):
            reconcile_week(patient_id, now_dt, db)

        run_id = state.get("agent_run_id")
        outcome_payload = {
            "rejected": bool(state.get("rejected", False)),
            "duplicate_exact": bool(state.get("duplicate_exact", False)),
            "upload_outcome": state.get("upload_outcome"),
            "report_id": state.get("report_id"),
            "flag_ids": state.get("flag_ids", []),
            "actions_taken": actions_taken,
            "red_flag": bool(state.get("red_flag", False)),
        }

        if run_id is None:
            run = AgentRun(
                trigger=trigger,
                started_at=now_str,
                node_path_json=json.dumps(path),
                outcome_json=json.dumps(outcome_payload),
            )
            db.add(run)
            db.flush()
            run_id = run.id
        else:
            run = db.get(AgentRun, run_id)
            if run is not None:
                run.node_path_json = json.dumps(path)
                run.outcome_json = json.dumps(outcome_payload)

        # Write audit_log when input processed or sweep actually took actions
        should_audit = trigger != "sweep" or actions_taken > 0
        if should_audit:
            if state.get("rejected"):
                action = f"{trigger}_rejected"
                reason = state.get("error") or "Input rejected."
            elif state.get("duplicate_exact"):
                action = "upload_duplicate_ignored"
                reason = "Exact duplicate upload counted once."
            elif trigger == "sweep":
                action = "sweep_completed"
                reason = f"Sweep ran ({actions_taken} action(s) taken)."
            else:
                action = f"{trigger}_processed"
                reason = state.get("message") or f"Processed {trigger}."

            db.add(
                AuditLog(
                    ts=now_str,
                    actor="agent",
                    patient_id=patient_id,
                    action=action,
                    reason=reason,
                    ref_json=json.dumps({"agent_run_id": run_id, **outcome_payload}),
                )
            )

        db.commit()
        return {"node_path": path, "agent_run_id": run_id}

    def route_after_validate(state: AgentState) -> str:
        return "finish" if state.get("rejected") else "dedupe"

    def route_after_dedupe(state: AgentState) -> str:
        if state.get("duplicate_exact"):
            return "finish"
        return "interpret" if state["trigger"] == "report" else "persist_inputs"

    graph = StateGraph(AgentState)
    graph.add_node("validate", validate_node)
    graph.add_node("dedupe", dedupe_node)
    graph.add_node("interpret", interpret_node)
    graph.add_node("persist_inputs", persist_inputs_node)
    graph.add_node("reconcile", reconcile_node)
    graph.add_node("assess", assess_node)
    graph.add_node("act", act_node)
    graph.add_node("summarise", summarise_node)
    graph.add_node("finish", finish_node)

    graph.set_entry_point("validate")
    graph.add_conditional_edges("validate", route_after_validate, {"finish": "finish", "dedupe": "dedupe"})
    graph.add_conditional_edges(
        "dedupe",
        route_after_dedupe,
        {"finish": "finish", "interpret": "interpret", "persist_inputs": "persist_inputs"},
    )
    graph.add_edge("interpret", "persist_inputs")
    graph.add_edge("persist_inputs", "reconcile")
    graph.add_edge("reconcile", "assess")
    graph.add_edge("assess", "act")
    graph.add_edge("act", "summarise")
    graph.add_edge("summarise", "finish")
    graph.add_edge("finish", END)

    return graph.compile()


def on_upload(
    db: Session,
    payload: UploadPayload | dict[str, Any],
    now: datetime,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """LangGraph entry point for activity event uploads."""
    payload_dict = payload.model_dump() if isinstance(payload, UploadPayload) else dict(payload)
    compiled = _build_graph(db, llm_client=llm_client)
    final_state = compiled.invoke(
        {
            "trigger": "upload",
            "patient_id": str(payload_dict.get("patient_id", "")),
            "planned_session_id": payload_dict.get("planned_session_id"),
            "payload": payload_dict,
            "now_str": format_dt(parse_dt(now)),
            "node_path": [],
        }
    )
    return {
        "outcome": final_state.get("upload_outcome"),
        "rejected": bool(final_state.get("rejected", False)),
        "duplicate_exact": bool(final_state.get("duplicate_exact", False)),
        "message": final_state.get("message") or final_state.get("error") or "",
        "error": final_state.get("error"),
        "flag_ids": final_state.get("flag_ids", []),
        "agent_run_id": final_state.get("agent_run_id"),
        "node_path": final_state.get("node_path", []),
        "summary": final_state.get("summary", ""),
    }


def on_report(
    db: Session,
    patient_id: str,
    planned_session_id: str,
    original_text: str,
    now: datetime,
    performed_date: str | None = None,
    equipment_used: str | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """LangGraph entry point for patient free-text reports."""
    compiled = _build_graph(db, llm_client=llm_client)
    final_state = compiled.invoke(
        {
            "trigger": "report",
            "patient_id": patient_id,
            "planned_session_id": planned_session_id,
            "original_text": original_text,
            "performed_date": performed_date,
            "equipment_used": equipment_used,
            "now_str": format_dt(parse_dt(now)),
            "node_path": [],
        }
    )
    return {
        "rejected": bool(final_state.get("rejected", False)),
        "error": final_state.get("error"),
        "message": final_state.get("message") or final_state.get("error") or "",
        "report_id": final_state.get("report_id"),
        "extraction_method": final_state.get("extraction_method"),
        "extraction": final_state.get("extraction"),
        "red_flag": bool(final_state.get("red_flag", False)),
        "banner": final_state.get("banner"),
        "flag_ids": final_state.get("flag_ids", []),
        "agent_run_id": final_state.get("agent_run_id"),
        "node_path": final_state.get("node_path", []),
        "summary": final_state.get("summary", ""),
    }


def on_answer(
    db: Session,
    clarification_id: int,
    answer: str,
    now: datetime,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """LangGraph entry point for answering a pending clarification."""
    clarif = db.get(Clarification, clarification_id)
    patient_id = clarif.patient_id if clarif else ""
    compiled = _build_graph(db, llm_client=llm_client)
    final_state = compiled.invoke(
        {
            "trigger": "answer",
            "patient_id": patient_id,
            "planned_session_id": clarif.planned_session_id if clarif else None,
            "clarification_id": clarification_id,
            "answer": answer,
            "now_str": format_dt(parse_dt(now)),
            "node_path": [],
        }
    )
    return {
        "rejected": bool(final_state.get("rejected", False)),
        "error": final_state.get("error"),
        "message": final_state.get("message") or final_state.get("error") or "",
        "flag_ids": final_state.get("flag_ids", []),
        "agent_run_id": final_state.get("agent_run_id"),
        "node_path": final_state.get("node_path", []),
        "summary": final_state.get("summary", ""),
    }


def on_sweep(
    db: Session,
    now: datetime,
    patient_id: str | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """LangGraph entry point for scheduled/manual gap sweeps."""
    now_str = format_dt(parse_dt(now))
    if patient_id is not None:
        target_ids = [patient_id]
    else:
        target_ids = db.scalars(select(Patient.id).order_by(Patient.id)).all()

    compiled = _build_graph(db, llm_client=llm_client)
    runs: list[dict[str, Any]] = []
    total_actions = 0
    for pid in target_ids:
        final_state = compiled.invoke(
            {
                "trigger": "sweep",
                "patient_id": pid,
                "now_str": now_str,
                "node_path": [],
            }
        )
        actions = int(final_state.get("actions_taken", 0))
        total_actions += actions
        runs.append(
            {
                "patient_id": pid,
                "agent_run_id": final_state.get("agent_run_id"),
                "actions_taken": actions,
                "flag_ids": final_state.get("flag_ids", []),
                "node_path": final_state.get("node_path", []),
                "summary": final_state.get("summary", ""),
            }
        )
    return {"runs": runs, "actions_taken": total_actions}
