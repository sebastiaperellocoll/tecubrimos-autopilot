"""Noticias y guías de la web (content/articulos/*.md).

Cada artículo es un archivo Markdown con una cabecera YAML entre líneas «---»:

    ---
    titulo: "¿Es obligatorio el seguro de vida del banco con la hipoteca?"
    fecha: 2026-12-10            # día en que se publica en la web (antes no aparece)
    categoria: vida              # salud | vida | decesos | general
    tipo: guia                   # guia | noticia
    descripcion: "Texto de 120-160 caracteres para Google y las redes."
    fuentes:
      - nombre: "Ley 5/2019, artículo 17 (BOE)"
        url: "https://www.boe.es/..."
    ---
    Texto del artículo en Markdown (## subtítulos, listas, tablas…).

Para elegir temas, sigue content/seo/plan.md: qué búsqueda trabaja cada página (para no competir
con ellas), los temas pendientes por prioridad, la temporada de cada mes y las reglas de escritura.

El nombre del archivo da la dirección: «2026-12-10-seguro-vida-hipoteca.md» se publica en
/noticias/seguro-vida-hipoteca/. Los artículos con fecha futura se quedan esperando: la web se
regenera cada mañana y los publica el día que toca.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import markdown
import yaml

CATEGORIAS = {"salud": "Salud", "vida": "Vida", "decesos": "Decesos", "general": "Seguros"}
TIPOS = {"guia": "Guía", "noticia": "Noticia"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.S)
_NOMBRE = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
_ENLACE_INTERNO = re.compile(r"\]\(/noticias/([a-z0-9-]+)/?(?:#[^)]*)?\)")


def today_madrid() -> date:
    return datetime.now(ZoneInfo("Europe/Madrid")).date()


def fecha_larga(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


@dataclass
class Article:
    slug: str
    titulo: str
    fecha: date
    categoria: str
    tipo: str
    descripcion: str
    cuerpo: str
    fuentes: list[dict] = field(default_factory=list)
    actualizado: date | None = None
    archivo: Path | None = None

    @property
    def url_path(self) -> str:
        return f"noticias/{self.slug}/"

    @property
    def categoria_nombre(self) -> str:
        return CATEGORIAS.get(self.categoria, self.categoria.capitalize())

    @property
    def tipo_nombre(self) -> str:
        return TIPOS.get(self.tipo, self.tipo.capitalize())

    @property
    def fecha_larga(self) -> str:
        return fecha_larga(self.fecha)

    @property
    def modificado(self) -> date:
        return self.actualizado or self.fecha

    @property
    def minutos(self) -> int:
        return max(1, math.ceil(len(re.findall(r"\w+", self.cuerpo)) / 200))

    @property
    def html(self) -> str:
        return markdown.markdown(self.cuerpo, extensions=["tables", "sane_lists"], output_format="html")

    @property
    def producto(self) -> str:
        """Clave del portal de cotización al que lleva el artículo."""
        return self.categoria if self.categoria in ("salud", "vida", "decesos") else "general"


def _as_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def load_article(path: Path) -> Article:
    text = path.read_text(encoding="utf-8")
    m = _FRONT.match(text)
    if not m:
        raise ValueError(f"{path.name}: falta la cabecera entre líneas «---»")
    meta = yaml.safe_load(m.group(1)) or {}
    nombre = _NOMBRE.match(path.name)
    slug = str(meta.get("slug") or (nombre.group(2) if nombre else path.stem))
    fecha = _as_date(meta.get("fecha")) or (date.fromisoformat(nombre.group(1)) if nombre else None)
    return Article(
        slug=slug,
        titulo=str(meta.get("titulo", "")).strip(),
        fecha=fecha,
        categoria=str(meta.get("categoria", "general")).strip(),
        tipo=str(meta.get("tipo", "guia")).strip(),
        descripcion=" ".join(str(meta.get("descripcion", "")).split()),
        cuerpo=m.group(2).strip() + "\n",
        fuentes=list(meta.get("fuentes") or []),
        actualizado=_as_date(meta.get("actualizado")),
        archivo=path,
    )


def load_articles(folder: Path) -> list[Article]:
    if not folder.exists():
        return []
    return [load_article(p) for p in sorted(folder.glob("*.md"))]


def validate_articles(articles: list[Article]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for a in articles:
        name = a.archivo.name if a.archivo else a.slug
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", a.slug):
            errors.append(f"{name}: la dirección «{a.slug}» solo puede llevar minúsculas, números y guiones")
        if a.slug in seen:
            errors.append(f"{name}: la dirección «{a.slug}» está repetida")
        seen.add(a.slug)
        if not a.titulo:
            errors.append(f"{name}: falta el título")
        elif len(a.titulo) > 90:
            errors.append(f"{name}: el título tiene {len(a.titulo)} caracteres (máximo 90)")
        if a.fecha is None:
            errors.append(f"{name}: falta la fecha")
        if a.categoria not in CATEGORIAS:
            errors.append(f"{name}: categoría «{a.categoria}» desconocida ({', '.join(CATEGORIAS)})")
        if a.tipo not in TIPOS:
            errors.append(f"{name}: tipo «{a.tipo}» desconocido ({', '.join(TIPOS)})")
        if not 70 <= len(a.descripcion) <= 170:
            errors.append(f"{name}: la descripción tiene {len(a.descripcion)} caracteres (entre 70 y 170)")
        if not a.fuentes:
            errors.append(f"{name}: añade al menos una fuente")
        for f in a.fuentes:
            if not isinstance(f, dict) or not f.get("nombre") or not str(f.get("url", "")).startswith("https://"):
                errors.append(f"{name}: cada fuente necesita «nombre» y una «url» que empiece por https://")
        if len(re.findall(r"\w+", a.cuerpo)) < 250:
            errors.append(f"{name}: el texto es demasiado corto para posicionar (mínimo 250 palabras)")
    # Enlaces internos: deben apuntar a un artículo que exista y que ya esté publicado ese día;
    # si no, el enlace daría error hasta que se publique el otro.
    por_slug = {a.slug: a for a in articles}
    for a in articles:
        name = a.archivo.name if a.archivo else a.slug
        for destino in _ENLACE_INTERNO.findall(a.cuerpo):
            otro = por_slug.get(destino)
            if otro is None:
                errors.append(f"{name}: enlaza a /noticias/{destino}/, que no existe")
            elif a.fecha and otro.fecha and otro.fecha > a.fecha:
                errors.append(f"{name}: enlaza a /noticias/{destino}/, que se publica más tarde ({otro.fecha})")
    return errors


def published(articles: list[Article], today: date | None = None) -> list[Article]:
    """Los artículos ya publicados, del más reciente al más antiguo."""
    today = today or today_madrid()
    return sorted((a for a in articles if a.fecha and a.fecha <= today),
                  key=lambda a: (a.fecha, a.slug), reverse=True)


def related(article: Article, pool: list[Article], n: int = 3) -> list[Article]:
    same = [a for a in pool if a.slug != article.slug and a.categoria == article.categoria]
    rest = [a for a in pool if a.slug != article.slug and a.categoria != article.categoria]
    return (same + rest)[:n]
