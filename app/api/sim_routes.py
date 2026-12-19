from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.graph import on_report, on_sweep, on_upload
from app.auth import get_current_user
from app.core.clock import advance_to_end_of_day, format_dt, get_sim_now, parse_dt, set_sim_now
from app.core.reconciler import reconcile_week
from app.db import get_db
from app.models import Patient, User
from seed.seed_data import reset_demo_data

router = APIRouter(prefix="/api/sim", tags=["simulation"])


class SetClockRequest(BaseModel):
    sim_now: str = Field(..., min_length=10, max_length=64)


class SweepRequest(BaseModel):
    patient_id: str | None = None


@router.post("/clock")
def update_sim_clock(
    body: SetClockRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        dt = parse_dt(body.sim_now)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid ISO datetime for simulated clock.")
    set_sim_now(db, dt)
    for pid in db.scalars(select(Patient.id)).all():
        reconcile_week(pid, dt, db)
    db.commit()
    return {
        "sim_now": format_dt(dt),
        "toast": f"Clock set to {dt.strftime('%a %H:%M')}.",
    }


@router.post("/advance-eod")
def advance_eod(
    body: SweepRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    current = get_sim_now(db)
    eod = advance_to_end_of_day(current)
    set_sim_now(db, eod)
    db.commit()
    target_pid = body.patient_id if body else None
    sweep_res = on_sweep(db, eod, patient_id=target_pid)
    return {
        "sim_now": format_dt(eod),
        "sweep": sweep_res,
        "toast": f"Clock set to {eod.strftime('%a %H:%M')}.",
    }


@router.post("/sweep")
def run_sweep_now(
    body: SweepRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now_dt = get_sim_now(db)
    target_pid = body.patient_id if body else None
    sweep_res = on_sweep(db, now_dt, patient_id=target_pid)
    return {
        "sim_now": format_dt(now_dt),
        "sweep": sweep_res,
        "toast": f"Sweep finished ({sweep_res['actions_taken']} update(s)).",
    }


@router.post("/reset")
def sim_reset(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    reset_demo_data(db)
    now_dt = get_sim_now(db)
    return {
        "ok": True,
        "sim_now": format_dt(now_dt),
        "toast": "Demo data reset.",
    }


@router.post("/meera-step1")
def sim_meera_step1(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now_dt = get_sim_now(db)
    payload = {
        "patient_id": "meera",
        "planned_session_id": "meera-2026-12-21",
        "event_id": "EVT-101",
        "performed_date": "2026-12-21",
        "completed_reps": 10,
        "equipment_used": "mat",
        "source": "phone",
    }
    r1 = on_upload(db, payload, now_dt)
    r2 = on_upload(db, payload, now_dt)
    return {"first": r1, "second": r2, "toast": r2["message"] or "Counted once."}


@router.post("/meera-step2")
def sim_meera_step2(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    now_dt = get_sim_now(db)
    res = on_report(
        db,
        patient_id="meera",
        planned_session_id="meera-2026-12-22",
        original_text="I stopped halfway through Tuesday's exercises because of discomfort.",
        now=now_dt,
    )
    return {"report": res, "toast": "Discomfort report saved."}
