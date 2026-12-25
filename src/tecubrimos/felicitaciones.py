"""Felicitaciones de las fiestas señaladas (content/felicitaciones.yaml).

Cada fiesta genera una pieza por año («felicitacion-<clave>-<año>») con día y hora fijos: sale ese día a
esa hora aunque no haya franja, y ese día no se publica ninguna otra pieza de la cola (que sigue al día
siguiente). Las fechas pueden ser fijas («12-25»), «el primer domingo de mayo» ({mes: 5, domingo: 1}) o
contadas desde el domingo de Pascua ({pascua: -3} es el Jueves Santo).
"""
from __future__ import annotations

import copy
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import load_yaml
from .content import HORA_RE, ID_RE, Post, post_from_dict

ARCHIVO = "felicitaciones.yaml"
PREFIJO = "felicitacion"
# Se generan las de los últimos días (para reintentar la historia o contestar comentarios) y las del
# próximo año largo (para que sus vídeos estén hechos y desplegados mucho antes del día).
DIAS_ATRAS = 10
DIAS_ADELANTE = 400
# El publicador corre de 07:07 a 22:37 (hora de Mallorca en invierno; una hora más tarde en verano).
HORA_MIN, HORA_MAX = "08:00", "22:30"

DIAS_SEMANA = {"lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2, "jueves": 3, "viernes": 4,
               "sabado": 5, "sábado": 5, "domingo": 6}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
_MD = re.compile(r"^(\d{2})-(\d{2})$")


def archivo(content_file: Path) -> Path:
    """content/felicitaciones.yaml, junto a content/posts.yaml."""
    return Path(content_file).parent / ARCHIVO


def cargar(path: Path) -> dict:
    path = Path(path)
    return (load_yaml(path) or {}) if path.exists() else {}


def hoy_madrid() -> date:
    return datetime.now(ZoneInfo("Europe/Madrid")).date()


# ── Fechas ──────────────────────────────────────────────────────
def pascua(year: int) -> date:
    """Domingo de Pascua (calendario gregoriano; algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def fecha_en(regla: Any, year: int) -> date:
    """Día de la fiesta en un año. Lanza ValueError si la regla no vale."""
    if isinstance(regla, str):
        m = _MD.match(regla.strip())
        try:
            if not m:
                raise ValueError
            return date(year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            raise ValueError(f"fecha «{regla}»: usa MM-DD (p. ej. 12-25)") from None
    if isinstance(regla, dict) and set(regla) == {"pascua"}:
        return pascua(year) + timedelta(days=int(regla["pascua"]))
    if isinstance(regla, dict) and "mes" in regla and len(regla) == 2:
        (dia, orden), = [(k, v) for k, v in regla.items() if k != "mes"]
        if str(dia).lower() not in DIAS_SEMANA:
            raise ValueError(f"fecha {regla}: «{dia}» no es un día de la semana")
        mes, orden, weekday = int(regla["mes"]), int(orden), DIAS_SEMANA[str(dia).lower()]
        if not 1 <= mes <= 12 or orden not in (1, 2, 3, 4, -1):
            raise ValueError(f"fecha {regla}: mes de 1 a 12 y orden 1, 2, 3, 4 o -1 (el último)")
        if orden > 0:
            first = date(year, mes, 1)
            return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (orden - 1))
        last = (date(year + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1))
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    raise ValueError(f"fecha {regla!r}: usa MM-DD, {{mes: 5, domingo: 1}} o {{pascua: -3}}")


def fecha_legible(dia: date) -> str:
    return f"{dia.day} de {MESES[dia.month - 1]}"


# ── Piezas ──────────────────────────────────────────────────────
def _con_año(value: Any, year: int, dia: date) -> Any:
    """Cambia {año} y {fecha} («25 de diciembre») en todos los textos."""
    if isinstance(value, str):
        return value.replace("{año}", str(year)).replace("{fecha}", fecha_legible(dia))
    if isinstance(value, list):
        return [_con_año(v, year, dia) for v in value]
    if isinstance(value, dict):
        return {k: _con_año(v, year, dia) for k, v in value.items()}
    return value


def _del_año(entry: dict, year: int) -> dict | None:
    """La fiesta con los cambios de ese año («por_año: {2026: {hora: …}}»), o None si ese año no sale."""
    por_año = entry.get("por_año") or {}
    cambio = por_año.get(year, por_año.get(str(year)))
    if cambio is False:
        return None
    out = {k: copy.deepcopy(v) for k, v in entry.items() if k != "por_año"}
    if isinstance(cambio, dict):
        out.update(copy.deepcopy(cambio))
    return out


def raw_de(entry: dict, year: int, ajustes: dict | None = None) -> dict | None:
    """El diccionario de pieza (como los de posts.yaml) de una fiesta en un año, o None si ese año no sale."""
    ajustes = ajustes or {}
    e = _del_año(entry, year)
    if e is None or e.get("activa") is False:
        return None
    dia = fecha_en(e["fecha"], year)
    clave = str(e.get("clave") or "").strip()
    texto = e.get("texto") or {}
    raw = {
        "id": f"{PREFIJO}-{clave}-{year}",
        "titulo": f"Felicitación: {e.get('nombre') or clave} {year}",
        "producto": e.get("producto") or "marca",
        "formato": e.get("formato") or "reel",
        "fecha": dia.isoformat(),
        "hora": str(e.get("hora") or ajustes.get("hora") or "12:00"),
        "felicitacion": clave,
        "solo": bool(e.get("solo", ajustes.get("solo", True))),
        "etiquetas": list(e.get("hashtags") or []),
        "diapositivas": copy.deepcopy(e.get("diapositivas") or []),
        "texto": {"gancho": texto.get("gancho") or "", "cuerpo": texto.get("cuerpo") or ""},
    }
    musica = e.get("musica", ajustes.get("musica"))
    if musica is not None:
        raw["musica"] = musica
    respaldo = e.get("musica_respaldo", ajustes.get("musica_respaldo"))
    if respaldo:
        raw["musica_respaldo"] = respaldo
    if e.get("historia") is False or ajustes.get("historias") is False:
        raw["historia"] = False
    return _con_año(raw, year, dia)


def piezas(data: dict, desde: date, hasta: date) -> list[Post]:
    """Felicitaciones cuyo día cae entre `desde` y `hasta` (ambos incluidos), por orden de fecha.
    Las fiestas con errores se saltan (validar() los cuenta)."""
    ajustes = data.get("ajustes") or {}
    out: list[Post] = []
    for entry in data.get("felicitaciones") or []:
        if not isinstance(entry, dict):
            continue
        for year in range(desde.year, hasta.year + 1):
            try:
                raw = raw_de(entry, year, ajustes)
            except (ValueError, TypeError, KeyError):
                continue
            if raw and desde <= date.fromisoformat(raw["fecha"]) <= hasta:
                out.append(post_from_dict(raw))
    return sorted(out, key=lambda p: (p.raw["fecha"], p.raw["hora"]))


def proximas(content_file: Path, hoy: date | None = None) -> list[Post]:
    """Las felicitaciones de los últimos DIAS_ATRAS días y de los próximos DIAS_ADELANTE."""
    hoy = hoy or hoy_madrid()
    return piezas(cargar(archivo(content_file)), hoy - timedelta(days=DIAS_ATRAS), hoy + timedelta(days=DIAS_ADELANTE))


def validar(data: dict, hoy: date | None = None) -> list[str]:
    """Errores de content/felicitaciones.yaml (las diapositivas y textos se validan luego como cualquier pieza)."""
    hoy = hoy or hoy_madrid()
    errors: list[str] = []
    if not data:
        return errors
    if not isinstance(data.get("felicitaciones") or [], list):
        return ["felicitaciones.yaml: «felicitaciones» debe ser una lista"]
    vistas: set[str] = set()
    ajustes = data.get("ajustes") or {}
    for i, entry in enumerate(data.get("felicitaciones") or [], 1):
        if not isinstance(entry, dict):
            errors.append(f"felicitaciones.yaml: la fiesta {i} no tiene el formato de las demás")
            continue
        clave = str(entry.get("clave") or "").strip()
        tag = f"[felicitación {clave or i}]"
        if not clave or not ID_RE.match(f"{PREFIJO}-{clave}-2026") or len(clave) > 40:
            errors.append(f"{tag} «clave» no válida (minúsculas, números y guiones)")
        if clave in vistas:
            errors.append(f"{tag} clave repetida")
        vistas.add(clave)
        if not entry.get("nombre"):
            errors.append(f"{tag} falta «nombre»")
        try:
            fecha_en(entry.get("fecha"), hoy.year)
        except (ValueError, TypeError) as exc:
            errors.append(f"{tag} {exc}")
            continue
        for year in (hoy.year, hoy.year + 1):
            try:
                raw = raw_de(entry, year, ajustes)
            except (ValueError, TypeError) as exc:
                errors.append(f"{tag} {year}: {exc}")
                continue
            if raw is None:
                continue
            hora = raw["hora"]
            if not HORA_RE.match(hora):
                errors.append(f"{tag} {year}: hora «{hora}» no válida (HH:MM)")
            elif not HORA_MIN <= hora <= HORA_MAX:
                errors.append(f"{tag} {year}: a las {hora} el publicador no está en marcha "
                              f"(elige entre las {HORA_MIN} y las {HORA_MAX})")
        por_año = entry.get("por_año") or {}
        if not isinstance(por_año, dict) or any(not str(k).isdigit() or not (v is False or isinstance(v, dict))
                                                for k, v in por_año.items()):
            errors.append(f"{tag} «por_año» debe ser {{AAAA: false}} o {{AAAA: {{campo: valor}}}}")
    return errors


def todas(content_file: Path, hoy: date | None = None) -> list[Post]:
    """La cola de content/posts.yaml más las felicitaciones de estos días y del próximo año."""
    from .content import load_posts

    return load_posts(content_file) + proximas(content_file, hoy)
