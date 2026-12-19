from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import Setting

IST = ZoneInfo("Asia/Kolkata")
DEFAULT_SIM_NOW = "2026-12-23T10:30:00+05:30"
SIM_NOW_KEY = "sim_now"


def parse_dt(value: str | datetime) -> datetime:
    """Parse an ISO-8601 datetime string or normalize a datetime to Asia/Kolkata."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def format_dt(dt: datetime) -> str:
    """Format a datetime as an ISO-8601 string in Asia/Kolkata."""
    return parse_dt(dt).isoformat()


def parse_date(value: str | date) -> date:
    """Parse an ISO-8601 date string (YYYY-MM-DD) into a date object."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return parse_dt(value).date()
    return date.fromisoformat(value)


def get_sim_now(db: Session) -> datetime:
    """Read the simulated clock from settings.sim_now (defaults to Wed 23 Dec 2026 10:30 IST)."""
    row = db.get(Setting, SIM_NOW_KEY)
    if row is None or not row.value:
        return parse_dt(DEFAULT_SIM_NOW)
    return parse_dt(row.value)


def set_sim_now(db: Session, now: datetime | str) -> datetime:
    """Persist the simulated clock to settings.sim_now."""
    dt = parse_dt(now)
    formatted = format_dt(dt)
    row = db.get(Setting, SIM_NOW_KEY)
    if row is None:
        row = Setting(key=SIM_NOW_KEY, value=formatted)
        db.add(row)
    else:
        row.value = formatted
    db.flush()
    return dt


def advance_to_end_of_day(now: datetime, day_end_hour: int = 22) -> datetime:
    """Advance the simulated clock past the day-end cutoff (22:05 IST)."""
    dt = parse_dt(now)
    target_today = dt.replace(hour=day_end_hour, minute=5, second=0, microsecond=0)
    if dt.time() < time(day_end_hour, 0):
        return target_today
    next_day = dt.date() + timedelta(days=1)
    return datetime.combine(next_day, time(day_end_hour, 5), tzinfo=IST)


def advance_hours(now: datetime, hours: float) -> datetime:
    """Advance the simulated clock by a given number of hours."""
    return parse_dt(now) + timedelta(hours=hours)
