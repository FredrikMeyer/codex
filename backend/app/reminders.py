"""Local calendar decisions shared by the settings preview and scheduled sender."""

import calendar
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .sqlite_storage import SqliteStorage

Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
WINDOW = timedelta(minutes=15)


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    zone: str = Field(default="Europe/Oslo", max_length=80)
    resume: str | None = None
    work: Literal["off", "daily", "friday"] = "off"
    at: Clock = "16:30"
    monthEnd: bool = False
    preventive: Clock | None = None
    ritalin: Clock | None = None
    report: bool = False
    backup: bool = False

    @field_validator("zone")
    @classmethod
    def validate_zone(cls, zone: str) -> str:
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, OSError) as error:
            raise ValueError("Unknown time zone") from error
        return zone

    @field_validator("resume")
    @classmethod
    def validate_resume(cls, value: str | None) -> str | None:
        if value is not None and (
            date.fromisoformat(value).isoformat() != value or value > "9998-12-31"
        ):
            raise ValueError("Use YYYY-MM-DD")
        return value


@lru_cache(maxsize=8)
def holidays(year: int) -> set[date]:
    """Match frontend/holidays.js, including its Gregorian Easter calculation."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    offset = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * offset) // 451
    month, day = divmod(h + offset - 7 * m + 114, 31)
    easter = date(year, month, day + 1)
    return {
        date(year, month, day)
        for month, day in [(1, 1), (5, 1), (5, 17), (12, 25), (12, 26)]
    } | {easter + timedelta(days=n) for n in [-3, -2, 0, 1, 39, 49, 50]}


def workday(day: date) -> bool:
    return day.weekday() < 5 and day not in holidays(day.year)


def work_check(settings: Preferences, day: date) -> str | None:
    if not workday(day):
        return None
    if settings.monthEnd:
        last = calendar.monthrange(day.year, day.month)[1]
        if not any(workday(day.replace(day=n)) for n in range(day.day + 1, last + 1)):
            return "month"
    if settings.work == "friday" and day.weekday() == 4:
        return "week"
    if settings.work == "daily":
        return "day"
    return None


def checks(settings: Preferences, day: date) -> Iterator[tuple[str, datetime]]:
    if settings.resume and day.isoformat() < settings.resume:
        return
    zone = ZoneInfo(settings.zone)
    for kind, clock in [
        (work_check(settings, day), settings.at),
        ("preventive", settings.preventive),
        ("ritalin", settings.ritalin),
        ("report", "10:00" if settings.report and day.day == 1 else None),
        ("backup", "10:00" if settings.backup else None),
    ]:
        if kind and clock:
            local = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=zone)
            # Spring gaps roll forward. Only use the first occurrence in autumn.
            yield kind, local.astimezone(UTC)


def next_check(settings: Preferences, now: datetime) -> str | None:
    start = now.astimezone(ZoneInfo(settings.zone)).date()
    if settings.resume:
        start = max(start, date.fromisoformat(settings.resume))
    for offset in range(40):
        if offset > (date.max - start).days:
            break
        day = start + timedelta(days=offset)
        upcoming = [at for _, at in checks(settings, day) if at > now]
        if upcoming:
            return min(upcoming).isoformat()
    return None


def work_message(store: SqliteStorage, code: str, day: date, kind: str) -> dict | None:
    latest = {}
    for entry in store.get_work_events(code):
        current = latest.get(entry["date"])
        if current is None or (entry["timestamp"], entry["id"]) > (
            current["timestamp"],
            current["id"],
        ):
            latest[entry["date"]] = entry
    today = day.isoformat()
    if today in latest and latest[today]["kind"] != "worked":
        return None
    start = day
    if kind == "month":
        start = day.replace(day=1)
    elif kind == "week":
        start = day - timedelta(days=day.weekday())
    missing = []
    while start <= day:
        if workday(start) and start.isoformat() not in latest:
            missing.append(start.isoformat())
        start += timedelta(days=1)
    if not missing and kind != "month":
        return None
    return {"kind": kind, "date": today, "missing": missing}


def message(store: SqliteStorage, code: str, day: date, kind: str) -> dict | None:
    if kind in ("day", "week", "month"):
        return work_message(store, code, day, kind)
    today = day.isoformat()
    if kind == "preventive" and any(
        e["date"] == today and e["preventive"] for e in store.get_events(code)
    ):
        return None
    if kind == "ritalin" and any(
        e["date"] == today for e in store.get_ritalin_events(code)
    ):
        return None
    return {"kind": kind, "date": today}
