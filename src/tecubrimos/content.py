"""Modelo de contenido: publicaciones, diapositivas, validación y ventanas de fechas."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from .config import load_yaml

PRODUCTS = ("salud", "vida", "decesos", "baja", "marca")
FORMATS = ("imagen", "carrusel", "reel", "historia")
TEMPLATES = ("portada", "dato", "lista", "mito", "frase", "compara", "texto", "cta", "felicitacion")
BACKGROUNDS = ("claro", "arena", "suave", "oscuro", "color")

# Campos obligatorios por plantilla
REQUIRED = {
    "portada": ["titulo"],
    "dato": ["cifra", "texto"],
    "lista": ["puntos"],
    "mito": ["mito", "realidad"],
    "frase": ["frase"],
    "compara": ["titulo", "izquierda", "derecha"],
    "texto": [],
    "cta": [],
    "felicitacion": ["titulo"],
}

# Adornos de la plantilla «felicitacion»
MOTIVOS = ("estrellas", "corazones", "confeti", "flores")

# Diapositivas permitidas por formato (mín, máx)
SLIDE_LIMITS = {
    "imagen": (1, 1),
    "historia": (1, 1),
    "carrusel": (2, 10),   # la API de Instagram admite hasta 10 elementos por carrusel
    "reel": (2, 12),
}

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
MD_RE = re.compile(r"^(\d{2})-(\d{2})$")
MD_FULL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HORA_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


@dataclass
class Slide:
    template: str
    data: dict

    @property
    def background(self) -> str | None:
        return self.data.get("fondo")


@dataclass
class Post:
    id: str
    titulo: str
    producto: str
    formato: str
    slides: list[Slide]
    gancho: str
    cuerpo: str
    hashtags: str = ""
    desde: str | None = None
    hasta: str | None = None
    fuentes: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    borrador: bool = False   # se valida y se renderiza, pero nunca se programa hasta quitarlo

    @property
    def is_vertical(self) -> bool:
        return self.formato in ("reel", "historia")

    @property
    def size(self) -> tuple[int, int]:
        return (1080, 1920) if self.is_vertical else (1080, 1350)

    def allowed_on(self, day: date) -> bool:
        """¿Se puede publicar este día según su ventana desde/hasta?"""
        return window_contains(self.desde, self.hasta, day)

    @property
    def fecha_fija(self) -> date | None:
        """Día fijo de publicación («fecha: AAAA-MM-DD», con «hora»): las felicitaciones de las fiestas."""
        try:
            return date.fromisoformat(str(self.raw["fecha"])) if self.raw.get("fecha") else None
        except ValueError:
            return None

    @property
    def hora_fija(self) -> str | None:
        hora = str(self.raw.get("hora") or "").strip()
        return hora if HORA_RE.match(hora) else None

    @property
    def es_felicitacion(self) -> bool:
        return bool(self.raw.get("felicitacion"))

    def expired_on(self, day: date) -> bool:
        """La ventana (con fecha completa) ya pasó: nunca se publicará."""
        if self.hasta and not MD_RE.match(str(self.hasta)):
            return day > date.fromisoformat(str(self.hasta))
        return False


def _parse_bound(value: str | None):
    if value is None or value == "":
        return None
    value = str(value)
    m = MD_RE.match(value)
    if m:
        return ("md", (int(m.group(1)), int(m.group(2))))
    return ("full", date.fromisoformat(value))


def window_contains(desde: str | None, hasta: str | None, day: date) -> bool:
    """Ventanas con fecha completa (AAAA-MM-DD) o anuales (MM-DD, se repiten cada año).

    Las anuales admiten cruzar el fin de año (p. ej. desde 12-15 hasta 01-10).
    """
    d = _parse_bound(desde)
    h = _parse_bound(hasta)
    if d is None and h is None:
        return True
    if (d and d[0] == "md") or (h and h[0] == "md"):
        md = (day.month, day.day)
        lo = d[1] if d and d[0] == "md" else ((d[1].month, d[1].day) if d else (1, 1))
        hi = h[1] if h and h[0] == "md" else ((h[1].month, h[1].day) if h else (12, 31))
        if lo <= hi:
            return lo <= md <= hi
        return md >= lo or md <= hi  # cruza fin de año
    if d and day < d[1]:
        return False
    if h and day > h[1]:
        return False
    return True


def _slide_from(raw: Any, post_id: str, idx: int) -> Slide:
    if not isinstance(raw, dict) or "plantilla" not in raw:
        raise ValueError(f"[{post_id}] la diapositiva {idx} necesita 'plantilla'")
    data = dict(raw)
    template = data.pop("plantilla")
    return Slide(template=template, data=data)


def post_from_dict(raw: dict) -> Post:
    pid = str(raw.get("id", "")).strip()
    texto = raw.get("texto") or {}
    slides = [_slide_from(s, pid, i + 1) for i, s in enumerate(raw.get("diapositivas") or [])]
    return Post(
        id=pid,
        titulo=str(raw.get("titulo", "")).strip(),
        producto=str(raw.get("producto", "")).strip(),
        formato=str(raw.get("formato", "")).strip(),
        slides=slides,
        gancho=str(texto.get("gancho", "")).strip(),
        cuerpo=str(texto.get("cuerpo", "")).strip(),
        hashtags=str(raw.get("hashtags", "") or "").strip(),
        desde=(str(raw["desde"]) if raw.get("desde") else None),
        hasta=(str(raw["hasta"]) if raw.get("hasta") else None),
        fuentes=list(raw.get("fuentes") or []),
        raw=raw,
        borrador=bool(raw.get("borrador")),
    )


def load_posts(path: Path) -> list[Post]:
    data = load_yaml(path)
    items = data.get("publicaciones") if isinstance(data, dict) else data
    return [post_from_dict(item) for item in (items or [])]


def validate_posts(posts: list[Post], hashtag_sets: dict | None = None, clips: dict | None = None) -> list[str]:
    """Devuelve la lista de errores (vacía si todo está bien).

    `clips`: catálogo de vídeos (content/clips.yaml) para comprobar los «clip:» de las diapositivas.
    """
    errors: list[str] = []
    seen: set[str] = set()
    hashtag_sets = hashtag_sets or {}
    for p in posts:
        tag = f"[{p.id or '¿sin id?'}]"
        if not ID_RE.match(p.id):
            errors.append(f"{tag} id no válido: usa minúsculas, números y guiones (3-60 caracteres)")
        if p.id in seen:
            errors.append(f"{tag} id repetido")
        seen.add(p.id)
        if p.producto not in PRODUCTS:
            errors.append(f"{tag} producto '{p.producto}' no válido ({', '.join(PRODUCTS)})")
        if p.formato not in FORMATS:
            errors.append(f"{tag} formato '{p.formato}' no válido ({', '.join(FORMATS)})")
        else:
            lo, hi = SLIDE_LIMITS[p.formato]
            if not lo <= len(p.slides) <= hi:
                errors.append(f"{tag} un {p.formato} necesita entre {lo} y {hi} diapositivas (tiene {len(p.slides)})")
        if not p.gancho:
            errors.append(f"{tag} falta texto.gancho (primera línea del texto de Instagram)")
        if len(p.gancho) > 150:
            errors.append(f"{tag} el gancho es largo ({len(p.gancho)} caracteres); Instagram corta a ~125")
        if p.hashtags and p.hashtags not in hashtag_sets:
            errors.append(f"{tag} conjunto de hashtags '{p.hashtags}' no existe en hashtags.yaml")
        for bound in (p.desde, p.hasta):
            if bound:
                try:
                    _parse_bound(bound)
                except ValueError:
                    errors.append(f"{tag} fecha no válida: {bound} (usa AAAA-MM-DD o MM-DD)")
        if p.raw.get("fecha") or p.raw.get("hora"):
            if p.fecha_fija is None or not MD_FULL_RE.match(str(p.raw.get("fecha"))):
                errors.append(f"{tag} «fecha» (día fijo) debe ser AAAA-MM-DD")
            if p.hora_fija is None:
                errors.append(f"{tag} «hora» (con «fecha») debe ser HH:MM, p. ej. 12:00")
            if p.desde or p.hasta:
                errors.append(f"{tag} una pieza con día fijo («fecha») no lleva «desde» ni «hasta»")
        etiquetas = p.raw.get("etiquetas")
        if etiquetas is not None and (not isinstance(etiquetas, list) or not all(
                isinstance(t, str) and re.fullmatch(r"#?\w+", t.strip()) for t in etiquetas)):
            errors.append(f"{tag} «etiquetas» debe ser una lista de hashtags (#Navidad…)")
        historia = p.raw.get("historia")
        if historia is not None and historia is not False:
            if not isinstance(historia, dict) or set(historia) - {"enlace", "pista"} or not all(
                    isinstance(v, str) and v.strip() for v in historia.values()):
                errors.append(f"{tag} «historia» debe ser false o {{enlace: <enlace corto>, pista: <texto>}}")
            elif p.formato != "reel":
                errors.append(f"{tag} «historia» solo se usa en reels (las piezas de formato historia ya lo son)")
        for i, s in enumerate(p.slides, 1):
            stag = f"{tag} diapositiva {i}"
            if s.template not in TEMPLATES:
                errors.append(f"{stag}: plantilla '{s.template}' no existe ({', '.join(TEMPLATES)})")
                continue
            for req in REQUIRED[s.template]:
                if not s.data.get(req):
                    errors.append(f"{stag}: falta el campo '{req}'")
            if s.background and s.background not in BACKGROUNDS:
                errors.append(f"{stag}: fondo '{s.background}' no válido ({', '.join(BACKGROUNDS)})")
            cid = s.data.get("clip")
            if cid is not None:
                if p.formato != "reel":
                    errors.append(f"{stag}: «clip» (vídeo de fondo) solo se usa en reels")
                elif clips is not None and str(cid) not in clips:
                    errors.append(f"{stag}: el clip «{cid}» no está en content/clips.yaml")
            if s.template == "felicitacion" and s.data.get("motivo") and s.data["motivo"] not in MOTIVOS:
                errors.append(f"{stag}: motivo '{s.data['motivo']}' no válido ({', '.join(MOTIVOS)})")
            if s.template == "lista" and len(s.data.get("puntos") or []) > 6:
                errors.append(f"{stag}: máximo 6 puntos por lista")
            if s.template == "compara":
                for side in ("izquierda", "derecha"):
                    col = s.data.get(side) or {}
                    if not col.get("titulo") or not col.get("puntos"):
                        errors.append(f"{stag}: '{side}' necesita titulo y puntos")
    return errors
