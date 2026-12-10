"""Franjas de publicación y elección de la siguiente pieza de la cola."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .content import Post

DAY_INDEX = {"lun": 0, "mar": 1, "mie": 2, "mié": 2, "jue": 3, "vie": 4, "sab": 5, "sáb": 5, "dom": 6}
DAY_NAMES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


@dataclass(frozen=True)
class Slot:
    start: datetime
    formats: tuple[str, ...] | None = None

    @property
    def key(self) -> str:
        return self.start.strftime("%Y-%m-%dT%H:%M")


def tz(schedule: dict) -> ZoneInfo:
    return ZoneInfo(schedule.get("zona_horaria", "Europe/Madrid"))


def slots_for_day(day: date, schedule: dict) -> list[Slot]:
    if schedule.get("pausa_total"):
        return []
    paused = {str(d) for d in (schedule.get("pausas") or [])}
    if day.isoformat() in paused:
        return []
    zone = tz(schedule)
    out: list[Slot] = []
    for f in schedule.get("franjas") or []:
        days = {DAY_INDEX[d.strip().lower()] for d in f.get("dias", [])}
        if day.weekday() not in days:
            continue
        hh, mm = (int(x) for x in str(f["hora"]).split(":"))
        start = datetime.combine(day, time(hh, mm), tzinfo=zone)
        formats = tuple(f["formatos"]) if f.get("formatos") else None
        out.append(Slot(start=start, formats=formats))
    return sorted(out, key=lambda s: s.start)


def open_slot(now: datetime, schedule: dict) -> Slot | None:
    """La franja abierta ahora mismo (empezó hace menos de `ventana_minutos`)."""
    zone = tz(schedule)
    now = now.astimezone(zone)
    window = timedelta(minutes=int(schedule.get("ventana_minutos", 90)))
    candidates: list[Slot] = []
    for d in (now.date() - timedelta(days=1), now.date()):
        candidates += slots_for_day(d, schedule)
    active = [s for s in candidates if s.start <= now < s.start + window]
    return active[-1] if active else None


def upcoming_slot(now: datetime, schedule: dict, within_minutes: int) -> Slot | None:
    """La próxima franja que empieza dentro de `within_minutes` (para esperar a su hora exacta)."""
    zone = tz(schedule)
    now = now.astimezone(zone)
    limit = now + timedelta(minutes=within_minutes)
    candidates: list[Slot] = []
    for d in (now.date(), now.date() + timedelta(days=1)):
        candidates += slots_for_day(d, schedule)
    upcoming = [s for s in candidates if now < s.start <= limit]
    return upcoming[0] if upcoming else None


def eligible(post: Post, day: date, formats: tuple[str, ...] | None, done: set[str]) -> bool:
    if post.id in done or post.borrador:
        return False
    if formats and post.formato not in formats:
        return False
    return post.allowed_on(day)


def next_post(posts: list[Post], done: set[str], day: date, formats: tuple[str, ...] | None = None) -> Post | None:
    """Primera pieza de la cola que aún no se ha publicado y cuya ventana permite publicarla hoy."""
    for p in posts:
        if eligible(p, day, formats, done):
            return p
    return None


def project_calendar(posts: list[Post], done: set[str], start: date, schedule: dict, days: int = 120) -> list[tuple[Slot, Post]]:
    """Simula el calendario: qué pieza saldría en cada franja a partir de `start`."""
    assigned = set(done)
    out: list[tuple[Slot, Post]] = []
    for i in range(days):
        d = start + timedelta(days=i)
        for slot in slots_for_day(d, schedule):
            p = next_post(posts, assigned, d, slot.formats)
            if p is None:
                continue
            assigned.add(p.id)
            out.append((slot, p))
        if len(assigned) >= len(posts):
            break
    return out
