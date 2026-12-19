from __future__ import annotations

import hashlib
import json


def compute_payload_hash(
    patient_id: str,
    planned_session_id: str,
    performed_date: str,
    completed_reps: int,
    equipment_used: str,
) -> str:
    """Compute a deterministic SHA-256 hash of normalized upload content."""
    canonical = json.dumps(
        {
            "patient_id": patient_id.strip(),
            "planned_session_id": planned_session_id.strip(),
            "performed_date": performed_date.strip(),
            "completed_reps": int(completed_reps),
            "equipment_used": equipment_used.strip().lower(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def short_hash(value: str, length: int = 12) -> str:
    """Return a short deterministic SHA-256 hex digest."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]
