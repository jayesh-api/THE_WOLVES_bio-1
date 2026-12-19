from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_clinician, require_patient_access
from app.config import settings
from app.core.clock import format_dt, get_sim_now
from app.core.interpreter import GeminiClient, LLMClient, _strip_json_fences, detect_red_flags
from app.core.reconciler import compute_patient_summary, get_patient_week_view
from app.db import get_db
from app.models import Clarification, Flag, MedicationItem, MedicationLog, Patient, Setting, User
from seed.seed_data import ensure_medications_seeded

router = APIRouter(tags=["extras"])


SHOP_CATALOG: list[dict] = [
    {
        "id": "fitbit-charge-6",
        "category": "wearables",
        "price_inr": 14999,
        "badge": {"en": "Popular Tracker", "hi": "लोकप्रिय ट्रैकर", "mr": "लोकप्रिय ट्रॅकर"},
        "icon": "watch",
        "tint": "bg-sky-soft text-sky-ink",
        "equipment_key": "fitbit",
        "name": {"en": "Fitbit Charge 6", "hi": "Fitbit Charge 6 ट्रैकर", "mr": "Fitbit Charge 6 ट्रॅकर"},
        "desc": {
            "en": "Tracks daily movement, gentle session minutes, heart rate, and sleep rhythm.",
            "hi": "दैनिक गतिविधि, व्यायाम मिनट, हृदय गति और नींद की लय ट्रैक करता है।",
            "mr": "दैनिक हालचाल, व्यायाम मिनिटे, हृदय गती आणि झोपेचा नमुना ट्रॅक करते.",
        },
        "rehab_fit": {
            "en": "Syncs reminders for home sessions",
            "hi": "घर के सत्रों के रिमाइंडर में मददगार",
            "mr": "घरच्या सत्रांसाठी रिमाइंडरमध्ये उपयुक्त",
        },
    },
    {
        "id": "fitbit-inspire-3",
        "category": "wearables",
        "price_inr": 8999,
        "badge": {"en": "Lightweight", "hi": "हल्का", "mr": "हलके"},
        "icon": "activity",
        "tint": "bg-leaf-soft text-leaf-ink",
        "equipment_key": "fitbit",
        "name": {"en": "Fitbit Inspire 3", "hi": "Fitbit Inspire 3 बैंड", "mr": "Fitbit Inspire 3 बँड"},
        "desc": {
            "en": "10-day battery band with gentle move alerts and daily active zone minutes.",
            "hi": "10-दिन की बैटरी और हल्के मूवमेंट अलर्ट वाला आसान फिटनेस बैंड।",
            "mr": "10-दिवसांची बॅटरी आणि हलक्या हालचालींचे अलर्ट देणारा सोपा बँड.",
        },
        "rehab_fit": {
            "en": "Ideal for step & routine tracking",
            "hi": "कदम और दिनचर्या ट्रैक करने के लिए उपयुक्त",
            "mr": "पावले आणि दैनंदिन सराव ट्रॅक करण्यासाठी उत्तम",
        },
    },
    {
        "id": "resistance-band-set",
        "category": "strength",
        "price_inr": 699,
        "badge": {"en": "Prescribed Match", "hi": "प्रिस्क्राइब्ड मैच", "mr": "सरावासाठी योग्य"},
        "icon": "band",
        "tint": "bg-sun-soft text-sun-ink",
        "equipment_key": "resistance band",
        "name": {
            "en": "Fabric Resistance Band Set (Light & Medium)",
            "hi": "रेज़िस्टेंस बैंड सेट (हल्का और मध्यम)",
            "mr": "रेझिस्टन्स बँड सेट (हलका व मध्यम)",
        },
        "desc": {
            "en": "Non-roll skin-friendly bands for gentle knee, shoulder, and arm strength sets.",
            "hi": "घुटने, कंधे और हाथ के सुरक्षित व्यायाम के लिए नॉन-स्लिप बैंड।",
            "mr": "गुडघे, खांदे आणि हातांच्या सुरक्षित ताकदीच्या सरावासाठी बँड.",
        },
        "rehab_fit": {
            "en": "Matches Exercise B alternatives",
            "hi": "स्ट्रेंथ सेट विकल्प के लिए उपयुक्त",
            "mr": "स्ट्रेंथ सेट पर्यायाशी सुसंगत",
        },
    },
    {
        "id": "neoprene-dumbbells-2kg",
        "category": "strength",
        "price_inr": 1199,
        "badge": {"en": "Clinic Plan Gear", "hi": "क्लिनिक प्लान गियर", "mr": "क्लिनिक प्लॅन साहित्य"},
        "icon": "dumbbell",
        "tint": "bg-sky-soft text-sky-ink",
        "equipment_key": "2 kg dumbbell",
        "name": {
            "en": "2 kg Neoprene Dumbbells (Pair)",
            "hi": "2 किग्रा नियोप्रीन डंबेल (जोड़ी)",
            "mr": "2 किलो निओप्रीन डंबेल (जोडी)",
        },
        "desc": {
            "en": "Soft matte anti-slip grip sized specifically for Exercise B home strength reps.",
            "hi": "एक्सरसाइज B के लिए आसान पकड़ वाले हल्के 2 किग्रा डंबेल।",
            "mr": "एक्सरसाइज B च्या घरच्या सरावासाठी सोयीस्कर 2 किलो डंबेल.",
        },
        "rehab_fit": {
            "en": "Prescribed for Exercise B",
            "hi": "एक्सरसाइज B के लिए निर्धारित",
            "mr": "एक्सरसाइज B साठी सुचवलेले",
        },
    },
    {
        "id": "rehab-yoga-mat",
        "category": "mobility",
        "price_inr": 1299,
        "badge": {"en": "Essential", "hi": "जरूरी", "mr": "आवश्यक"},
        "icon": "mat",
        "tint": "bg-leaf-soft text-leaf-ink",
        "equipment_key": "mat",
        "name": {
            "en": "Cushioned 6mm Rehab Yoga Mat",
            "hi": "6mm कुशन्ड रिहैब योगा मैट",
            "mr": "6mm कुशन रिहॅब योगा मॅट",
        },
        "desc": {
            "en": "Joint-friendly dense cushioning for range-of-motion floor movements.",
            "hi": "जोड़ों के आराम और रेंज-ऑफ-मोशन व्यायाम के लिए मोटा नॉन-स्लिप मैट।",
            "mr": "सांध्यांच्या आरामासाठी आणि मोबिलिटी सरावासाठी जाड मऊ मॅट.",
        },
        "rehab_fit": {
            "en": "Prescribed for Exercise A",
            "hi": "एक्सरसाइज A के लिए निर्धारित",
            "mr": "एक्सरसाइज A साठी सुचवलेले",
        },
    },
    {
        "id": "foam-roller-recovery",
        "category": "recovery",
        "price_inr": 899,
        "badge": {"en": "Recovery", "hi": "रिकवरी", "mr": "रिकव्हरी"},
        "icon": "roller",
        "tint": "bg-dusk-soft text-dusk-ink",
        "equipment_key": "foam pad",
        "name": {
            "en": "Smooth High-Density Foam Roller",
            "hi": "सॉफ्ट हाई-डेंसिटी फोम रोलर",
            "mr": "स्मूद हाय-डेन्सिटी फोम रोलर",
        },
        "desc": {
            "en": "Gentle warm-up support for calves, back, and post-session cooldown.",
            "hi": "पिंडली, पीठ और व्यायाम के बाद आराम के लिए हल्का फोम रोलर।",
            "mr": "पाय, पाठ आणि व्यायामानंतरच्या आरामासाठी हलका फोम रोलर.",
        },
        "rehab_fit": {
            "en": "Supports gentle mobility",
            "hi": "हल्की मोबिलिटी में मददगार",
            "mr": "सौम्य मोबिलिटीसाठी उपयुक्त",
        },
    },
    {
        "id": "hot-cold-gel-pack",
        "category": "recovery",
        "price_inr": 499,
        "badge": {"en": "Comfort Care", "hi": "आराम देखभाल", "mr": "आराम काळजी"},
        "icon": "thermometer",
        "tint": "bg-coral-soft text-coral-ink",
        "equipment_key": "towel",
        "name": {
            "en": "Reusable Hot & Cold Gel Pack",
            "hi": "रीयूज़ेबल हॉट और कोल्ड जेल पैक",
            "mr": "पुनर्वापर करता येणारा हॉट अँड कोल्ड जेल पॅक",
        },
        "desc": {
            "en": "Soft strap-on wrap for soothing warmth or cool comfort after gentle activity.",
            "hi": "व्यायाम के बाद सिकाई या ठंडक देने वाला मुलायम जेल पैक।",
            "mr": "सरावानंतर शेक किंवा थंडावा देणारा मऊ पट्टा असलेला जेल पॅक.",
        },
        "rehab_fit": {
            "en": "General home comfort item",
            "hi": "घरेलू आराम के लिए",
            "mr": "घरगुती आरामासाठी",
        },
    },
    {
        "id": "knee-compression-sleeve",
        "category": "support",
        "price_inr": 749,
        "badge": {"en": "Joint Support", "hi": "जोड़ों का सहारा", "mr": "सांध्यांचा आधार"},
        "icon": "shield",
        "tint": "bg-sun-soft text-sun-ink",
        "equipment_key": "chair",
        "name": {
            "en": "Breathable Knee Support Sleeve",
            "hi": "ब्रीदेबल नी सपोर्ट स्लीव",
            "mr": "श्वास घेता येणारा गुडघा सपोर्ट स्लीव्ह",
        },
        "desc": {
            "en": "Lightweight woven sleeve designed for everyday comfort around the house.",
            "hi": "घर में रोजमर्रा की गतिविधि के दौरान हल्के सहारे के लिए।",
            "mr": "घरातील दैनंदिन हालचालीदरम्यान हलक्या आधारासाठी उपयुक्त.",
        },
        "rehab_fit": {
            "en": "Ask clinician before changing routine",
            "hi": "रूटीन बदलने से पहले क्लिनिशियन से पूछें",
            "mr": "व्यायाम बदलण्यापूर्वी डॉक्टरांना विचारा",
        },
    },
]


class BagUpdateRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=64)
    delta: int = Field(default=1, ge=-10, le=10)


class MedicationCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    dosage: str = Field(default="1 dose", max_length=128)
    slot: Literal["morning", "afternoon", "evening"] = "morning"
    schedule_time: str = Field(default="08:00", min_length=4, max_length=8)
    instructions: str = Field(default="", max_length=300)


class MedicationLogRequest(BaseModel):
    status: Literal["taken", "missed"]
    note: str = Field(default="", max_length=300)


class NotificationDismissRequest(BaseModel):
    notification_id: str = Field(..., min_length=1, max_length=128)


def _get_json_setting(db: Session, key: str, default: object) -> object:
    row = db.get(Setting, key)
    if row is None:
        return default
    try:
        return json.loads(row.value)
    except ValueError:
        return default


def _set_json_setting(db: Session, key: str, value: object) -> None:
    payload = json.dumps(value)
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=payload))
    else:
        row.value = payload
    db.commit()


def _build_bag_payload(db: Session, patient_id: str) -> dict:
    raw = _get_json_setting(db, f"patient_bag:{patient_id}", {})
    bag_map = raw if isinstance(raw, dict) else {}
    catalog_by_id = {item["id"]: item for item in SHOP_CATALOG}
    items = []
    total_qty = 0
    total_inr = 0
    for item_id, qty in bag_map.items():
        if item_id in catalog_by_id and isinstance(qty, int) and qty > 0:
            item = catalog_by_id[item_id]
            line_total = item["price_inr"] * qty
            total_qty += qty
            total_inr += line_total
            items.append({"item": item, "qty": qty, "line_total_inr": line_total})
    return {"items": items, "total_qty": total_qty, "total_inr": total_inr}


def _build_medications_payload(db: Session, patient_id: str) -> dict:
    ensure_medications_seeded(db, patient_id=patient_id)
    now_dt = get_sim_now(db)
    today_str = now_dt.date().isoformat()
    now_hhmm = now_dt.strftime("%H:%M")

    meds = db.scalars(
        select(MedicationItem)
        .where(MedicationItem.patient_id == patient_id, MedicationItem.active.is_(True))
        .order_by(MedicationItem.schedule_time.asc(), MedicationItem.id.asc())
    ).all()

    today_logs = db.scalars(
        select(MedicationLog)
        .where(MedicationLog.patient_id == patient_id, MedicationLog.scheduled_date == today_str)
        .order_by(MedicationLog.id.desc())
    ).all()
    log_by_med: dict[int, MedicationLog] = {}
    for lg in today_logs:
        if lg.medication_id not in log_by_med:
            log_by_med[lg.medication_id] = lg

    med_rows = []
    taken_count = 0
    missed_count = 0
    pending_count = 0
    for m in meds:
        lg = log_by_med.get(m.id)
        status = lg.status if lg else "pending"
        overdue = status == "pending" and m.schedule_time <= now_hhmm
        if status == "taken":
            taken_count += 1
        elif status == "missed":
            missed_count += 1
        else:
            pending_count += 1
        med_rows.append(
            {
                "id": m.id,
                "name": m.name,
                "dosage": m.dosage,
                "slot": m.slot,
                "schedule_time": m.schedule_time,
                "instructions": m.instructions,
                "today_status": status,
                "overdue": overdue,
                "logged_at": lg.logged_at if lg else None,
                "note": lg.note if lg else "",
            }
        )

    med_lookup = {m.id: m for m in db.scalars(select(MedicationItem).where(MedicationItem.patient_id == patient_id)).all()}
    history_logs = db.scalars(
        select(MedicationLog)
        .where(MedicationLog.patient_id == patient_id)
        .order_by(MedicationLog.id.desc())
        .limit(20)
    ).all()

    history = [
        {
            "id": lg.id,
            "medication_id": lg.medication_id,
            "medication_name": med_lookup[lg.medication_id].name if lg.medication_id in med_lookup else "Medication",
            "dosage": med_lookup[lg.medication_id].dosage if lg.medication_id in med_lookup else "",
            "scheduled_date": lg.scheduled_date,
            "status": lg.status,
            "logged_at": lg.logged_at,
            "note": lg.note,
        }
        for lg in history_logs
    ]

    total = len(med_rows)
    adherence_pct = round((taken_count / total) * 100) if total else 0
    return {
        "patient_id": patient_id,
        "today": today_str,
        "sim_now": format_dt(now_dt),
        "medications": med_rows,
        "summary": {
            "total": total,
            "taken": taken_count,
            "missed": missed_count,
            "pending": pending_count,
            "adherence_pct": adherence_pct,
        },
        "history": history,
    }


def _build_notifications_payload(db: Session, patient_id: str) -> dict:
    med_data = _build_medications_payload(db, patient_id)
    now_dt = get_sim_now(db)
    today_str = now_dt.date().isoformat()
    now_hhmm = now_dt.strftime("%H:%M")

    dismissed_raw = _get_json_setting(db, f"notif_dismissed:{patient_id}", [])
    dismissed_ids = set(dismissed_raw) if isinstance(dismissed_raw, list) else set()

    sessions = get_patient_week_view(patient_id, db)
    pending_clarifs = db.scalars(
        select(Clarification)
        .where(Clarification.patient_id == patient_id, Clarification.status == "pending")
        .order_by(Clarification.id.desc())
    ).all()

    notifications: list[dict] = []
    clarif_sessions: set[str] = set()

    # Safety check: never remind/nag on a session with discomfort or an open review
    unsafe_to_remind_sessions = {
        s["planned_session_id"] for s in sessions if s["concern"] != "none" or s["review"] != "none"
    }

    for c in pending_clarifs:
        clarif_sessions.add(c.planned_session_id)
        if c.planned_session_id in unsafe_to_remind_sessions:
            continue
        nid = f"clarif-{c.id}"
        if nid in dismissed_ids:
            continue
        sess = next((s for s in sessions if s["planned_session_id"] == c.planned_session_id), None)
        notifications.append(
            {
                "id": nid,
                "category": "session",
                "kind": "forgot_to_log",
                "severity": "warning",
                "title": "Did you forget to log this session?",
                "body": c.question,
                "planned_session_id": c.planned_session_id,
                "scheduled_date": sess["scheduled_date"] if sess else "",
                "clarification_id": c.id,
                "action_type": "log_or_answer",
            }
        )

    for s in sessions:
        sid = s["planned_session_id"]
        if sid in unsafe_to_remind_sessions or sid in clarif_sessions:
            continue
        if s["completion"] == "unknown" or (s["completion"] == "due_today" and s["scheduled_date"] < today_str):
            nid = f"sess-miss-{sid}"
            if nid in dismissed_ids:
                continue
            notifications.append(
                {
                    "id": nid,
                    "category": "session",
                    "kind": "session_missed",
                    "severity": "alert",
                    "title": f"Session unlogged ({s['scheduled_date']})",
                    "body": f"No log recorded yet for {s['exercise_name'].split(':')[0]}. Did you complete it or skip?",
                    "planned_session_id": sid,
                    "scheduled_date": s["scheduled_date"],
                    "action_type": "log_session",
                }
            )
        elif s["completion"] == "due_today" and now_hhmm >= "17:30":
            nid = f"sess-due-{sid}-{today_str}"
            if nid in dismissed_ids:
                continue
            notifications.append(
                {
                    "id": nid,
                    "category": "session",
                    "kind": "session_due",
                    "severity": "info",
                    "title": "Today's session waiting for your log",
                    "body": f"Remember to log {s['exercise_name'].split(':')[0]} ({s['target_reps']} reps) before end of day.",
                    "planned_session_id": sid,
                    "scheduled_date": s["scheduled_date"],
                    "action_type": "log_session",
                }
            )

    for med in med_data["medications"]:
        if med["today_status"] == "missed":
            nid = f"med-miss-{med['id']}-{today_str}"
            if nid in dismissed_ids:
                continue
            notifications.append(
                {
                    "id": nid,
                    "category": "medication",
                    "kind": "medication_missed",
                    "severity": "warning",
                    "title": f"Medication missed: {med['name']}",
                    "body": f"Marked as did not take ({med['schedule_time']} · {med['dosage']}).",
                    "medication_id": med["id"],
                    "action_type": "open_medications",
                }
            )
        elif med["overdue"]:
            nid = f"med-due-{med['id']}-{today_str}"
            if nid in dismissed_ids:
                continue
            notifications.append(
                {
                    "id": nid,
                    "category": "medication",
                    "kind": "medication_due",
                    "severity": "info",
                    "title": f"Medication reminder: {med['name']}",
                    "body": f"Scheduled at {med['schedule_time']} ({med['dosage']}). Log whether you took it.",
                    "medication_id": med["id"],
                    "action_type": "open_medications",
                }
            )

    session_alerts = sum(1 for n in notifications if n["category"] == "session")
    med_alerts = sum(1 for n in notifications if n["category"] == "medication")
    return {
        "patient_id": patient_id,
        "sim_now": format_dt(now_dt),
        "unread_count": len(notifications),
        "counts": {
            "session_alerts": session_alerts,
            "medication_alerts": med_alerts,
        },
        "notifications": notifications,
    }


@router.get("/api/shop/catalog")
def get_shop_catalog() -> dict:
    return {"items": SHOP_CATALOG}


@router.get("/api/patients/{patient_id}/shop/bag")
def get_patient_bag(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    return _build_bag_payload(db, patient_id)


@router.post("/api/patients/{patient_id}/shop/bag")
def update_patient_bag(
    patient_id: str,
    body: BagUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    if not any(i["id"] == body.item_id for i in SHOP_CATALOG):
        raise HTTPException(status_code=404, detail="Shop item not found.")
    raw = _get_json_setting(db, f"patient_bag:{patient_id}", {})
    bag = dict(raw) if isinstance(raw, dict) else {}
    next_qty = max(0, int(bag.get(body.item_id, 0)) + body.delta)
    if next_qty == 0:
        bag.pop(body.item_id, None)
    else:
        bag[body.item_id] = next_qty
    _set_json_setting(db, f"patient_bag:{patient_id}", bag)
    return {**_build_bag_payload(db, patient_id), "toast": "Bag updated."}


@router.post("/api/patients/{patient_id}/shop/checkout")
def checkout_patient_bag(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    _set_json_setting(db, f"patient_bag:{patient_id}", {})
    return {**_build_bag_payload(db, patient_id), "toast": "Demo order placed!"}


@router.get("/api/patients/{patient_id}/medications")
def get_patient_medications(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    return _build_medications_payload(db, patient_id)


@router.post("/api/patients/{patient_id}/medications")
def add_patient_medication(
    patient_id: str,
    body: MedicationCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    item = MedicationItem(
        patient_id=patient_id,
        name=body.name.strip(),
        dosage=body.dosage.strip() or "1 dose",
        slot=body.slot,
        schedule_time=body.schedule_time.strip(),
        instructions=body.instructions.strip(),
        active=True,
    )
    db.add(item)
    db.commit()
    return {**_build_medications_payload(db, patient_id), "toast": "Medication added."}


@router.post("/api/patients/{patient_id}/medications/{med_id}/log")
def log_patient_medication(
    patient_id: str,
    med_id: int,
    body: MedicationLogRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    med = db.get(MedicationItem, med_id)
    if med is None or med.patient_id != patient_id or not med.active:
        raise HTTPException(status_code=404, detail="Medication not found.")

    now_dt = get_sim_now(db)
    today_str = now_dt.date().isoformat()
    existing = db.scalars(
        select(MedicationLog).where(
            MedicationLog.medication_id == med_id,
            MedicationLog.patient_id == patient_id,
            MedicationLog.scheduled_date == today_str,
        )
    ).first()
    if existing is None:
        db.add(
            MedicationLog(
                medication_id=med_id,
                patient_id=patient_id,
                scheduled_date=today_str,
                status=body.status,
                logged_at=format_dt(now_dt),
                note=body.note.strip(),
            )
        )
    else:
        existing.status = body.status
        existing.logged_at = format_dt(now_dt)
        existing.note = body.note.strip()
    db.commit()
    toast = f"{med.name} marked as {'taken' if body.status == 'taken' else 'not taken'}."
    return {**_build_medications_payload(db, patient_id), "toast": toast}


@router.delete("/api/patients/{patient_id}/medications/{med_id}")
def delete_patient_medication(
    patient_id: str,
    med_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    med = db.get(MedicationItem, med_id)
    if med is None or med.patient_id != patient_id:
        raise HTTPException(status_code=404, detail="Medication not found.")
    med.active = False
    db.commit()
    return {**_build_medications_payload(db, patient_id), "toast": "Medication removed."}


@router.get("/api/patients/{patient_id}/notifications")
def get_patient_notifications(
    patient_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    return _build_notifications_payload(db, patient_id)


@router.post("/api/patients/{patient_id}/notifications/dismiss")
def dismiss_patient_notification(
    patient_id: str,
    body: NotificationDismissRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    dismissed_raw = _get_json_setting(db, f"notif_dismissed:{patient_id}", [])
    dismissed = list(dismissed_raw) if isinstance(dismissed_raw, list) else []
    if body.notification_id not in dismissed:
        dismissed.append(body.notification_id)
    _set_json_setting(db, f"notif_dismissed:{patient_id}", dismissed)
    return _build_notifications_payload(db, patient_id)


@router.get("/api/clinician/notifications")
def get_clinician_notifications(
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    patients = db.scalars(select(Patient).where(Patient.clinician_id == user.id)).all()
    p_names = {p.id: p.name for p in patients}
    open_flags = db.scalars(
        select(Flag)
        .where(Flag.patient_id.in_(list(p_names.keys()) or ["__none__"]), Flag.status == "open")
        .order_by(Flag.id.desc())
    ).all()
    items = [
        {
            "id": f"flag-{f.id}",
            "patient_id": f.patient_id,
            "patient_name": p_names.get(f.patient_id, f.patient_id),
            "type": f.type,
            "priority": f.priority,
            "reason": f.reason,
            "created_at": f.created_at,
        }
        for f in open_flags
    ]
    return {"unread_count": len(items), "notifications": items}


class AssistantAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=800)
    language: Literal["en", "hi", "mr"] = "en"
    history: list[dict[str, Any]] = Field(default_factory=list)
    mode: Literal["search", "voice"] = "search"


def _build_assistant_context(db: Session, patient_id: str) -> dict:
    pat = db.get(Patient, patient_id)
    now_dt = get_sim_now(db)
    sessions = get_patient_week_view(patient_id, db)
    summary = compute_patient_summary(patient_id, db)
    med_data = _build_medications_payload(db, patient_id)
    notif_data = _build_notifications_payload(db, patient_id)
    bag = _build_bag_payload(db, patient_id)

    return {
        "patient_name": pat.name if pat else patient_id,
        "appointment_date": pat.appointment_date if pat else "",
        "sim_now": format_dt(now_dt),
        "summary": summary,
        "sessions": [
            {
                "date": s["scheduled_date"],
                "exercise": s["exercise_name"],
                "target_reps": s["target_reps"],
                "prescribed_equipment": s["prescribed_equipment"],
                "completion": s["completion"],
                "timeliness": s["timeliness"],
                "concern": s["concern"],
                "equipment_used": s["equipment_used"],
            }
            for s in sessions
        ],
        "medications": [
            {
                "name": m["name"],
                "dosage": m["dosage"],
                "time": m["schedule_time"],
                "slot": m["slot"],
                "status_today": m["today_status"],
            }
            for m in med_data["medications"]
        ],
        "medication_summary": med_data["summary"],
        "alerts": [
            {"category": n["category"], "kind": n["kind"], "title": n["title"], "body": n["body"]}
            for n in notif_data["notifications"]
        ],
        "shop_items": [
            {"name": i["name"]["en"], "category": i["category"], "price_inr": i["price_inr"]}
            for i in SHOP_CATALOG
        ],
        "bag_qty": bag["total_qty"],
        "app_features": {
            "navigation_tray": "Single bottom tray with Plan, Medications, Shop, and Settings.",
            "top_right_bell": "Notification bell in the top-right corner opens session miss/forgot-log and medication alerts.",
            "settings_modal": "Settings contains Language (English/Hindi/Marathi), Display Version (Desktop/Phone/Auto), Switch User, Care Plan Details, and Demo Simulation Tools.",
            "pages": ["/patient (Plan, Log session with voice dictation, Updates)", "/medications (Taken vs Did Not Take tracker)", "/shop (Fitbit wearables & rehab gear)"],
            "languages": ["English (en)", "Hindi (hi)", "Marathi (mr)"],
            "voice": "Rejoy AI mascot launches Siri-style Gemini voice assistant that listens and speaks replies in EN/HI/MR.",
        },
    }


def _fallback_assistant_reply(question: str, lang: str, ctx: dict) -> tuple[str, str]:
    q = question.lower()
    if detect_red_flags(question):
        replies = {
            "hi": "यदि आपको छाती में दर्द, चक्कर या सुन्नपन जैसा कोई गंभीर लक्षण महसूस हो रहा है, तो तुरंत व्यायाम रोकें और आपातकालीन चिकित्सा सहायता लें या डॉक्टर राव से संपर्क करें।",
            "mr": "जर तुम्हाला छातीत दुखणे, चक्कर येणे किंवा सुन्नपणा अशी गंभीर लक्षणे जाणवत असतील, तर लगेच व्यायाम थांबवा आणि तात्काळ वैद्यकीय मदत घ्या किंवा डॉ. राव यांच्याशी संपर्क साधा.",
            "en": "If you are having serious symptoms such as chest pain, dizziness, or numbness, stop exercising right away and seek urgent medical care or contact Dr. Rao.",
        }
        return replies.get(lang, replies["en"]), "none"

    if any(w in q or w in question for w in ("med", "pill", "tablet", "medicine", "दवा", "गोळी", "औषध")):
        taken = [m["name"] for m in ctx["medications"] if m["status_today"] == "taken"]
        missed = [m["name"] for m in ctx["medications"] if m["status_today"] == "missed"]
        pending = [m["name"] for m in ctx["medications"] if m["status_today"] == "pending"]
        if lang == "hi":
            return (
                f"आज आपकी दवा सूची: ली गई — {', '.join(taken) or 'कोई नहीं'}; नहीं ली गई — {', '.join(missed) or 'कोई नहीं'}; बाकी — {', '.join(pending) or 'कोई नहीं'}।",
                "medications",
            )
        if lang == "mr":
            return (
                f"आजच्या औषधांची स्थिती: घेतलेली — {', '.join(taken) or 'काहीही नाही'}; न घेतलेली — {', '.join(missed) or 'काहीही नाही'}; बाकी — {', '.join(pending) or 'काहीही नाही'}.",
                "medications",
            )
        return (
            f"Today's medications: Taken — {', '.join(taken) or 'none'}; Not taken — {', '.join(missed) or 'none'}; Pending — {', '.join(pending) or 'none'}. Open Medications to update anytime.",
            "medications",
        )

    if any(w in q or w in question for w in ("shop", "fitbit", "buy", "gear", "band", "dumbbell", "mat", "खरीद", "शॉप", "फिटबिट")):
        if lang == "hi":
            return "रीहब शॉप में Fitbit Charge 6, Fitbit Inspire 3, रेज़िस्टेंस बैंड, 2 किग्रा डंबेल, योगा मैट, फोम रोलर और नी सपोर्ट उपलब्ध हैं। आप बैग में जोड़कर डेमो ऑर्डर आज़मा सकते हैं।", "shop"
        if lang == "mr":
            return "रीहॅब शॉपमध्ये Fitbit Charge 6, Fitbit Inspire 3, रेझिस्टन्स बँड, 2 किलो डंबेल, योगा मॅट, फोम रोलर आणि गुडघा सपोर्ट उपलब्ध आहेत. तुम्ही बॅगेत जोडून डेमो ऑर्डर तपासू शकता.", "shop"
        return "The Rejoy Shop lists Fitbit Charge 6 (₹14,999), Fitbit Inspire 3 (₹8,999), resistance bands, 2 kg dumbbells, rehab mats, foam rollers, and knee sleeves.", "shop"

    if any(w in q or w in question for w in ("miss", "forgot", "alert", "notif", "reminder", "छूट", "भूल", "अलर्ट", "चुक", "सूचना")):
        sess_alerts = [a for a in ctx["alerts"] if a["category"] == "session"]
        if sess_alerts:
            first = sess_alerts[0]["body"]
            if lang == "hi":
                return f"आपके पास {len(sess_alerts)} सत्र अलर्ट हैं। {first}", "notifications"
            if lang == "mr":
                return f"तुमच्याकडे {len(sess_alerts)} सत्र सूचना आहेत. {first}", "notifications"
            return f"You have {len(sess_alerts)} session alert(s): {first}", "notifications"
        if lang == "hi":
            return "फिलहाल कोई छूटा हुआ या अनलॉग्ड सत्र अलर्ट नहीं है। आप ऊपर घंटी आइकन से कभी भी जांच सकते हैं।", "notifications"
        if lang == "mr":
            return "सध्या कोणतीही चुकलेली किंवा न नोंदवलेली सत्र सूचना नाही. तुम्ही वरच्या बेल आयकॉनवरून कधीही तपासू शकता.", "notifications"
        return "You have no active missed or unlogged session alerts right now. Tap Alerts anytime to review reminders.", "notifications"

    done = ctx["summary"]["completed"]
    total = ctx["summary"]["total_sessions"]
    if lang == "hi":
        return (
            f"नमस्ते {ctx['patient_name']}, इस सप्ताह आपके {total} में से {done} सत्र पूर्ण दर्ज हैं। आप प्लान, लॉग (वॉइस सहित), दवाइयाँ, शॉप और भाषा बदलने के लिए ऊपर के बटन उपयोग कर सकते हैं।",
            "log",
        )
    if lang == "mr":
        return (
            f"नमस्कार {ctx['patient_name']}, या आठवड्यात {total} पैकी {done} सत्रे पूर्ण नोंदवली आहेत. तुम्ही नियोजन, व्हॉइस लॉग, औषधे, शॉप आणि भाषा बदलण्यासाठी वरील बटणे वापरू शकता.",
            "log",
        )
    return (
        f"Hi {ctx['patient_name']}, you have {done} of {total} rehab sessions confirmed complete this week. You can log sessions by voice or form, track taken vs missed medicines, browse Fitbit gear in Shop, and switch between English, Hindi, and Marathi.",
        "log",
    )


def _format_history_lines(history: list[dict] | None) -> str:
    if not history:
        return ""
    lines = []
    for item in history[-6:]:
        if not isinstance(item, dict):
            continue
        role = "User" if item.get("role") == "user" else "Rejoy AI"
        text = str(item.get("text", "")).strip()
        if text:
            lines.append(f"{role}: {text[:400]}")
    return "\n".join(lines)


def _parse_assistant_json_or_text(raw: str, default_action: str) -> tuple[str, str]:
    cleaned = _strip_json_fences(raw or "").strip()
    if not cleaned:
        return "", default_action
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            reply = str(parsed.get("reply", "")).strip()
            action = str(parsed.get("suggested_action", "none")).strip()
            if action not in ("none", "log", "medications", "shop", "notifications", "settings"):
                action = default_action
            return reply, action
    except Exception:
        pass
    # If Gemini returned natural conversational text instead of strict JSON, preserve it instead of dropping to a canned fallback.
    if not cleaned.startswith("{"):
        return cleaned, "none"
    return "", default_action


def answer_app_assistant(
    db: Session,
    *,
    patient_id: str,
    question: str,
    language: Literal["en", "hi", "mr"] = "en",
    history: list[dict] | None = None,
    mode: Literal["search", "voice"] = "search",
    llm_client: LLMClient | None = None,
) -> dict:
    ctx = _build_assistant_context(db, patient_id)
    fallback_reply, fallback_action = _fallback_assistant_reply(question, language, ctx)

    client = llm_client
    if client is None and settings.gemini_api_key:
        client = GeminiClient(timeout_s=30.0, temperature=0.75)

    if client is None:
        return {
            "reply": fallback_reply,
            "suggested_action": fallback_action,
            "source": "fallback",
            "language": language,
        }

    lang_names = {"en": "English", "hi": "Hindi (Devanagari script)", "mr": "Marathi (Devanagari script)"}
    length_hint = (
        "Keep your response warm, conversational, and spoken-friendly in 2 to 4 natural sentences."
        if mode == "voice"
        else "Give a clear, genuinely helpful, engaging response tailored to the question (usually 2 to 6 natural sentences, no rigid boilerplate or raw markdown asterisks)."
    )
    history_block = _format_history_lines(history)
    prompt = (
        "You are Rejoy AI, powered by Gemini — a warm, smart, conversational AI companion inside the Rejoy recovery app.\n"
        f"Respond naturally in {lang_names.get(language, 'English')}. {length_hint}\n"
        "BE FREE & NON-REPETITIVE:\n"
        "- Freely answer ANY question the user asks: general knowledge, explanations, rehab & mobility tips, nutrition/sleep basics, motivation, everyday curiosity, tech questions, OR questions about their Rejoy data and features.\n"
        "- NEVER refuse general questions or claim you can only talk about the app.\n"
        "- NEVER repeat earlier openings, wording, or status summaries verbatim; only mention their session counts, meds, or shop items when relevant to their question.\n"
        "- When referencing the patient's own sessions, medicines, alerts, or shop catalog prices, use only the verified facts in APP_CONTEXT_JSON (never invent personal medical records).\n"
        "- CLINICAL SAFETY: Never diagnose medical conditions or change prescribed medications/exercise targets. If urgent red-flag symptoms (such as chest pain, dizziness, or numbness) come up, advise stopping right away and contacting Dr. Rao or emergency care.\n"
        'Return ONLY valid JSON: {"reply": "...", "suggested_action": "none|log|medications|shop|notifications|settings"}\n\n'
        f"APP_CONTEXT_JSON:\n{json.dumps(ctx, ensure_ascii=False)}\n"
        + (f"\nRECENT_CHAT_HISTORY:\n{history_block}\n" if history_block else "")
        + f"\nUSER_QUESTION:\n{question}"
    )
    try:
        raw = client.generate(prompt)
        reply, action = _parse_assistant_json_or_text(raw, fallback_action)
        if reply:
            return {
                "reply": reply,
                "suggested_action": action,
                "source": "llm",
                "language": language,
            }
    except Exception:
        pass

    return {
        "reply": fallback_reply,
        "suggested_action": fallback_action,
        "source": "fallback",
        "language": language,
    }


@router.post("/api/patients/{patient_id}/assistant")
def ask_patient_assistant(
    patient_id: str,
    body: AssistantAskRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    return answer_app_assistant(
        db,
        patient_id=patient_id,
        question=body.question.strip(),
        language=body.language,
        history=body.history,
        mode=body.mode,
    )


def process_voice_audio(
    db: Session,
    *,
    patient_id: str,
    audio_bytes: bytes,
    mime_type: str,
    language: Literal["en", "hi", "mr"] = "en",
    mode: Literal["transcribe", "ask"] = "ask",
    fallback_transcript: str = "",
    history: list[dict] | None = None,
    llm_client: GeminiClient | None = None,
) -> dict:
    if not audio_bytes and not fallback_transcript.strip():
        raise HTTPException(status_code=422, detail="Empty audio recording.")
    if len(audio_bytes) > 6 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Audio clip too large.")

    client = llm_client
    if client is None and settings.gemini_api_key:
        client = GeminiClient(timeout_s=30.0, temperature=0.0 if mode == "transcribe" else 0.75)
    if client is None:
        if mode == "ask" and fallback_transcript.strip():
            res = answer_app_assistant(
                db,
                patient_id=patient_id,
                question=fallback_transcript.strip(),
                language=language,
                history=history,
                mode="voice",
            )
            return {**res, "transcript": fallback_transcript.strip()}
        if mode == "transcribe" and fallback_transcript.strip():
            return {"transcript": fallback_transcript.strip(), "language": language, "source": "speech"}
        raise HTTPException(status_code=503, detail="Gemini audio requires GEMINI_API_KEY.")

    lang_names = {"en": "English", "hi": "Hindi", "mr": "Marathi"}
    lang_label = lang_names.get(language, "English")

    if mode == "transcribe":
        prompt = (
            f"Transcribe this spoken patient audio note accurately in {lang_label}. "
            'If there is only silence or background noise with no clear words, return {"transcript": ""}. '
            'Return ONLY valid JSON: {"transcript": "..."}'
        )
        try:
            raw = client.generate_with_audio(prompt, audio_bytes, mime_type=mime_type)
            parsed = json.loads(_strip_json_fences(raw))
            transcript = str(parsed.get("transcript", "")).strip() or fallback_transcript.strip()
            return {"transcript": transcript, "language": language, "source": "llm"}
        except Exception as exc:
            if fallback_transcript.strip():
                return {"transcript": fallback_transcript.strip(), "language": language, "source": "speech"}
            raise HTTPException(status_code=502, detail=f"Gemini audio transcription failed: {exc}") from exc

    ctx = _build_assistant_context(db, patient_id)
    history_block = _format_history_lines(history)
    prompt = (
        "You are Rejoy AI, powered by Gemini — a warm, smart, conversational AI voice companion inside the Rejoy recovery app.\n"
        f"First listen carefully to the attached audio and transcribe what the user actually said (expected language: {lang_label}; also handle English, Hindi, or Marathi naturally).\n"
        'If the audio contains only silence or noise with no intelligible speech, return {"transcript": "", "reply": "", "suggested_action": "none"}.\n'
        f"Otherwise answer the user freely, naturally, and freshly in {lang_label} (2 to 4 spoken-friendly sentences, NO raw markdown or repetitive templates). "
        "You can answer ANY general question, health/wellness/exercise tip, everyday curiosity, OR Rejoy app question; only mention their personal session counts or medications when relevant to what they asked, using only verified values from APP_CONTEXT_JSON.\n"
        "SAFETY RULES: Never diagnose or alter prescribed doses/exercise plans; for chest pain, dizziness, or numbness advise stopping right away and contacting Dr. Rao or emergency care.\n"
        'Return ONLY valid JSON: {"transcript": "...", "reply": "...", "suggested_action": "none|log|medications|shop|notifications|settings"}\n\n'
        f"APP_CONTEXT_JSON:\n{json.dumps(ctx, ensure_ascii=False)}"
        + (f"\n\nRECENT_CHAT_HISTORY:\n{history_block}" if history_block else "")
    )
    try:
        raw = client.generate_with_audio(prompt, audio_bytes, mime_type=mime_type)
        parsed = json.loads(_strip_json_fences(raw))
        transcript = str(parsed.get("transcript", "")).strip() or fallback_transcript.strip()
        reply = str(parsed.get("reply", "")).strip()
        action = str(parsed.get("suggested_action", "none")).strip()
        if action not in ("none", "log", "medications", "shop", "notifications", "settings"):
            action = "none"
        if not transcript and not reply:
            silent_msg = {
                "en": "I didn't catch that. Tap Mic or Voice Mode and speak a bit closer.",
                "hi": "मैं ठीक से सुन नहीं पाया। माइक या वॉइस मोड दबाकर थोड़ा पास से बोलें।",
                "mr": "मला स्पष्ट ऐकू आले नाही. माइक किंवा व्हॉइस मोडवर टॅप करून थोडे जवळून बोला.",
            }
            return {
                "transcript": "",
                "reply": silent_msg.get(language, silent_msg["en"]),
                "suggested_action": "none",
                "source": "llm",
                "language": language,
                "silent": True,
            }
        if not reply and transcript:
            follow = answer_app_assistant(
                db,
                patient_id=patient_id,
                question=transcript,
                language=language,
                history=history,
                mode="voice",
                llm_client=client,
            )
            return {**follow, "transcript": transcript}
        return {
            "transcript": transcript or "(Voice question)",
            "reply": reply or "I heard you, go ahead and ask again.",
            "suggested_action": action,
            "source": "llm",
            "language": language,
        }
    except Exception as exc:
        if fallback_transcript.strip():
            follow = answer_app_assistant(
                db,
                patient_id=patient_id,
                question=fallback_transcript.strip(),
                language=language,
                history=history,
                mode="voice",
                llm_client=client,
            )
            return {**follow, "transcript": fallback_transcript.strip()}
        raise HTTPException(status_code=502, detail=f"Gemini audio ask failed: {exc}") from exc


@router.post("/api/patients/{patient_id}/voice/transcribe")
async def transcribe_patient_voice(
    patient_id: str,
    audio: UploadFile = File(...),
    language: Literal["en", "hi", "mr"] = Form("en"),
    fallback_transcript: str = Form(""),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    audio_bytes = await audio.read()
    return process_voice_audio(
        db,
        patient_id=patient_id,
        audio_bytes=audio_bytes,
        mime_type=audio.content_type or "audio/webm",
        language=language,
        mode="transcribe",
        fallback_transcript=fallback_transcript,
    )


@router.post("/api/patients/{patient_id}/voice/ask")
async def ask_patient_voice_audio(
    patient_id: str,
    audio: UploadFile = File(...),
    language: Literal["en", "hi", "mr"] = Form("en"),
    fallback_transcript: str = Form(""),
    history_json: str = Form("[]"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    require_patient_access(patient_id, user, db)
    audio_bytes = await audio.read()
    try:
        history = json.loads(history_json or "[]")
        if not isinstance(history, list):
            history = []
    except Exception:
        history = []
    return process_voice_audio(
        db,
        patient_id=patient_id,
        audio_bytes=audio_bytes,
        mime_type=audio.content_type or "audio/webm",
        language=language,
        mode="ask",
        fallback_transcript=fallback_transcript,
        history=history,
    )
