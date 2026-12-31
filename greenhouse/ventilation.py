"""Berechnung der Lüftungszeiten. Alle Vergleiche laufen in UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import sunrise, sunset

from .config import TIMEZONE

FIXED_DURATION = timedelta(minutes=20)
SUN_OFFSET = timedelta(hours=1)
LOCAL = ZoneInfo(TIMEZONE)


@dataclass(frozen=True)
class Phase:
    name: str
    start: datetime
    end: datetime


def _local(day: date, clock_time: time) -> datetime:
    return datetime.combine(day, clock_time, tzinfo=LOCAL).astimezone(timezone.utc)


def phases_for_day(config: dict, day: date, lat: float, lon: float) -> list[Phase]:
    phases = []
    observer = Observer(latitude=lat, longitude=lon)

    if config.get("morning"):
        start = sunrise(observer, date=day, tzinfo=timezone.utc) + SUN_OFFSET
        phases.append(Phase("Morgens", start, start + FIXED_DURATION))
    if config.get("midday"):
        start = _local(day, time(12, 0))
        phases.append(Phase("Mittags", start, start + FIXED_DURATION))
    if config.get("evening"):
        start = sunset(observer, date=day, tzinfo=timezone.utc) - SUN_OFFSET
        phases.append(Phase("Abends", start, start + FIXED_DURATION))

    for custom in config.get("custom") or []:
        try:
            start_time = time.fromisoformat(custom["start"])
            end_time = time.fromisoformat(custom["end"])
        except (KeyError, TypeError, ValueError):
            continue  # eine kaputte Phase darf die übrigen nicht verhindern
        if start_time == end_time:
            continue
        end_day = day + timedelta(days=1) if end_time < start_time else day
        phases.append(
            Phase(custom.get("name") or "Individuell", _local(day, start_time), _local(end_day, end_time))
        )
    return phases


def active_phase(config: dict, now: datetime, lat: float, lon: float) -> Phase | None:
    """Laufende Phase; bei Überschneidung die, die zuletzt endet."""
    today = now.astimezone(LOCAL).date()
    # Der Vortag gehört dazu, weil eine Phase über Mitternacht laufen kann.
    candidates = [
        phase
        for day in (today - timedelta(days=1), today)
        for phase in phases_for_day(config, day, lat, lon)
        if phase.start <= now < phase.end
    ]
    return max(candidates, key=lambda phase: phase.end, default=None)
