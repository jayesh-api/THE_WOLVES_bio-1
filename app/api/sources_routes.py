from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth import require_clinician
from app.config import settings
from app.db import get_db
from app.integrations.refresh import get_sources_status, on_refresh_sources
from app.models import User

router = APIRouter(tags=["sources"])


class RefreshSourcesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.get("/api/sources")
@router.get("/api/references")
def list_sources(
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    status = get_sources_status(db)
    return {
        **status,
        "olostep_configured": bool(settings.olostep_api_key),
    }


@router.post("/api/sources/refresh")
def refresh_sources_endpoint(
    request: Request,
    body: RefreshSourcesBody | None = Body(default=None),
    user: User = Depends(require_clinician),
    db: Session = Depends(get_db),
) -> dict:
    if "url" in request.query_params:
        raise HTTPException(status_code=422, detail="Refresh endpoint accepts no URL.")
    res = on_refresh_sources(db, now=datetime.now(timezone.utc))
    counts = res.get("counts", {"ok": 0, "changed": 0, "failed": 0})
    return {
        **res,
        "olostep_configured": bool(settings.olostep_api_key),
        "toast": f"Sources refreshed. {counts['ok']} ok, {counts['changed']} changed.",
    }
