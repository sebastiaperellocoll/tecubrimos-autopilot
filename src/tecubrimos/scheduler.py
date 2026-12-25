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
    post_id: str | None = None   # franja reservada a una pieza con día y hora fijos (las felicitaciones)
    solo: bool = False           # ese día no sale ninguna otra pieza

    @property
    def key(self) -> str:
        base = self.start.strftime("%Y-%m-%dT%H:%M")
        return f"{base} {self.post_id}" if self.post_id else base


def tz(schedule: dict) -> ZoneInfo:
    return ZoneInfo(schedule.get("zona_horaria", "Europe/Madrid"))


def fixed_slots(posts: list[Post], schedule: dict) -> dict[date, list[Slot]]:
    """Franjas reservadas de las piezas con día y hora fijos («fecha» y «hora»: las felicitaciones)."""
    zone = tz(schedule)
    out: dict[date, list[Slot]] = {}
    for p in posts:
        dia, hora = p.fecha_fija, p.hora_fija
        if dia is None or not hora or p.borrador:
            continue
        hh, mm = (int(x) for x in hora.split(":"))
        start = datetime.combine(dia, time(hh, mm), tzinfo=zone)
        out.setdefault(dia, []).append(Slot(start=start, post_id=p.id, solo=bool(p.raw.get("solo"))))
    return out


def slots_for_day(day: date, schedule: dict, fijas: dict[date, list[Slot]] | None = None) -> list[Slot]:
    """Franjas de un día. `fijas` (ver fixed_slots): las de las piezas con día y hora fijos; si alguna es
    «solo» (las felicitaciones), ese día no hay más franjas. Las pausas cuentan para todas."""
    if schedule.get("pausa_total"):
        return []
    paused = {str(d) for d in (schedule.get("pausas") or [])}
    if day.isoformat() in paused:
        return []
    especiales = sorted((fijas or {}).get(day) or [], key=lambda s: s.start)
    if any(s.solo for s in especiales):
        return especiales
    zone = tz(schedule)
    out: list[Slot] = list(especiales)
    for f in schedule.get("franjas") or []:
        days = {DAY_INDEX[d.strip().lower()] for d in f.get("dias", [])}
        if day.weekday() not in days:
            continue
        hh, mm = (int(x) for x in str(f["hora"]).split(":"))
        start = datetime.combine(day, time(hh, mm), tzinfo=zone)
        formats = tuple(f["formatos"]) if f.get("formatos") else None
        out.append(Slot(start=start, formats=formats))
    return sorted(out, key=lambda s: s.start)


def slot_end(slot: Slot, schedule: dict) -> datetime:
    """Hasta cuándo sigue abierta una franja: `ventana_minutos` después de su hora (por si GitHub lanza tarde
    el publicador). Las reservadas, como mucho hasta medianoche: una felicitación no sale al día siguiente."""
    end = slot.start + timedelta(minutes=int(schedule.get("ventana_minutos", 90)))
    if slot.post_id:
        midnight = datetime.combine(slot.start.date() + timedelta(days=1), time(0, 0), tzinfo=slot.start.tzinfo)
        end = min(end, midnight)
    return end


def open_slots(now: datetime, schedule: dict, fijas: dict[date, list[Slot]] | None = None) -> list[Slot]:
    """Franjas abiertas ahora mismo (empezaron hace menos de `ventana_minutos`), de la más antigua a la última."""
    zone = tz(schedule)
    now = now.astimezone(zone)
    candidates: list[Slot] = []
    for d in (now.date() - timedelta(days=1), now.date()):
        candidates += slots_for_day(d, schedule, fijas)
    return [s for s in candidates if s.start <= now < slot_end(s, schedule)]


def open_slot(now: datetime, schedule: dict, fijas: dict[date, list[Slot]] | None = None) -> Slot | None:
    """La última franja abierta ahora mismo."""
    active = open_slots(now, schedule, fijas)
    return active[-1] if active else None


def upcoming_slots(now: datetime, schedule: dict, within_minutes: int,
                   fijas: dict[date, list[Slot]] | None = None) -> list[Slot]:
    """Franjas que empiezan dentro de `within_minutes`, por orden."""
    zone = tz(schedule)
    now = now.astimezone(zone)
    limit = now + timedelta(minutes=within_minutes)
    candidates: list[Slot] = []
    for d in (now.date(), now.date() + timedelta(days=1)):
        candidates += slots_for_day(d, schedule, fijas)
    return sorted((s for s in candidates if now < s.start <= limit), key=lambda s: s.start)


def upcoming_slot(now: datetime, schedule: dict, within_minutes: int,
                  fijas: dict[date, list[Slot]] | None = None) -> Slot | None:
    """La próxima franja que empieza dentro de `within_minutes` (para esperar a su hora exacta)."""
    upcoming = upcoming_slots(now, schedule, within_minutes, fijas)
    return upcoming[0] if upcoming else None


def eligible(post: Post, day: date, formats: tuple[str, ...] | None, done: set[str]) -> bool:
    if post.id in done or post.borrador:
        return False
    if post.fecha_fija is not None:   # las de día y hora fijos no van en la cola: tienen su franja reservada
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
    """Simula el calendario: qué pieza saldría en cada franja a partir de `start` (con las felicitaciones en
    su día)."""
    assigned = set(done)
    fijas = fixed_slots(posts, schedule)
    by_id = {p.id: p for p in posts}
    out: list[tuple[Slot, Post]] = []
    for i in range(days):
        d = start + timedelta(days=i)
        for slot in slots_for_day(d, schedule, fijas):
            if slot.post_id:
                p = by_id.get(slot.post_id)
                if p is None or p.id in assigned:
                    continue
            else:
                p = next_post(posts, assigned, d, slot.formats)
                if p is None:
                    continue
            assigned.add(p.id)
            out.append((slot, p))
        if len(assigned) >= len(posts):
            break
    return out
