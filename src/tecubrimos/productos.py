"""Páginas de producto de la web (content/productos/*.md): las que posicionan en Google para
«seguro de salud», «seguro de vida» y «seguro de decesos» y recogen las peticiones de precio.

Cada archivo es Markdown con una cabecera YAML entre líneas «---»:

    ---
    producto: salud                     # salud | vida | decesos | baja
    principal: true                     # la página principal del producto (una por producto);
                                        # false = página para un caso concreto (autónomos, hipoteca…)
    caso: "Para autónomos"              # solo en las de caso concreto: nombre corto para enlaces y migas
    portada: {etiqueta, titulo, texto, boton}   # opcional: aviso en la portada, bajo las tarjetas
    titulo: "Texto de la pestaña y de Google (se añade « | Te Cubrimos»)"
    h1: "Título visible de la página"
    descripcion: "Entre 70 y 170 caracteres: lo que enseña Google bajo el título."
    entradilla: "Primer párrafo, junto al formulario."
    puntos: ["Ventaja 1", "Ventaja 2", "Ventaja 3"]
    actualizado: 2026-12-10             # fecha de la última revisión del texto (va al sitemap)
    faq:                                # preguntas frecuentes (también van como datos estructurados)
      - pregunta: "¿…?"
        respuesta: "…"
    fuentes:
      - nombre: "…"
        url: "https://…"
    ---
    Texto en Markdown (## subtítulos, listas, tablas y enlaces).

El nombre del archivo da la dirección: «seguro-de-salud.md» se publica en /seguro-de-salud/.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import markdown
import yaml

from .articles import Article, _as_date, published

PRODUCTOS = {"salud": "Salud", "vida": "Vida", "decesos": "Decesos", "baja": "Baja laboral"}
_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.S)
_ENLACE_NOTICIA = re.compile(r"\]\(/noticias/([a-z0-9-]+)/?(?:#[^)]*)?\)")
_ENLACE_PAGINA = re.compile(r"\]\(/([a-z0-9-]+)/?(?:#[^)]*)?\)")
# Páginas que genera la web sin archivo en content/productos ni content/paginas.
PAGINAS_FIJAS = frozenset({"noticias", "presupuesto"})


@dataclass
class Producto:
    slug: str
    producto: str
    titulo: str
    h1: str
    descripcion: str
    entradilla: str
    cuerpo: str
    puntos: list[str] = field(default_factory=list)
    faq: list[dict] = field(default_factory=list)
    fuentes: list[dict] = field(default_factory=list)
    actualizado: date | None = None
    principal: bool = True
    caso: str = ""
    archivo: Path | None = None
    herramienta: dict = field(default_factory=dict)
    portada: dict = field(default_factory=dict)   # aviso en la portada, bajo las tarjetas de producto

    @property
    def url_path(self) -> str:
        return f"{self.slug}/"

    @property
    def nombre(self) -> str:
        return PRODUCTOS.get(self.producto, self.producto.capitalize())

    @property
    def html(self) -> str:
        return markdown.markdown(self.cuerpo, extensions=["tables", "sane_lists"], output_format="html")


def load_producto(path: Path) -> Producto:
    text = path.read_text(encoding="utf-8")
    m = _FRONT.match(text)
    if not m:
        raise ValueError(f"{path.name}: falta la cabecera entre líneas «---»")
    meta = yaml.safe_load(m.group(1)) or {}
    return Producto(
        slug=path.stem,
        producto=str(meta.get("producto", "")).strip(),
        titulo=str(meta.get("titulo", "")).strip(),
        h1=str(meta.get("h1", "")).strip(),
        descripcion=" ".join(str(meta.get("descripcion", "")).split()),
        entradilla=" ".join(str(meta.get("entradilla", "")).split()),
        cuerpo=m.group(2).strip() + "\n",
        puntos=[str(x) for x in (meta.get("puntos") or [])],
        faq=list(meta.get("faq") or []),
        fuentes=list(meta.get("fuentes") or []),
        actualizado=_as_date(meta.get("actualizado")),
        principal=bool(meta.get("principal", True)),
        caso=str(meta.get("caso") or "").strip(),
        archivo=path,
        herramienta=dict(meta.get("herramienta") or {}),
        portada=dict(meta.get("portada") or {}),
    )


def load_productos(folder: Path) -> list[Producto]:
    if not folder.exists():
        return []
    orden = list(PRODUCTOS)
    items = [load_producto(p) for p in sorted(folder.glob("*.md"))]
    return sorted(items, key=lambda p: (orden.index(p.producto) if p.producto in orden else 99, not p.principal, p.slug))


def principales(productos: list[Producto]) -> list[Producto]:
    return [p for p in productos if p.principal]


def casos(productos: list[Producto], producto: str) -> list[Producto]:
    return [p for p in productos if p.producto == producto and not p.principal]


def validate_productos(productos: list[Producto], articulos: list[Article], today: date,
                       otras_paginas: set[str] | None = None) -> list[str]:
    """Errores que impedirían publicar las páginas de producto tal como están hoy."""
    errors: list[str] = []
    publicados = {a.slug for a in published(articulos, today)}
    existentes = {a.slug for a in articulos}
    paginas = {p.slug for p in productos} | PAGINAS_FIJAS | set(otras_paginas or ())
    vistos: set[str] = set()
    for p in productos:
        name = p.archivo.name if p.archivo else p.slug
        if p.producto not in PRODUCTOS:
            errors.append(f"{name}: producto «{p.producto}» desconocido ({', '.join(PRODUCTOS)})")
        elif p.principal and p.producto in vistos:
            errors.append(f"{name}: ya hay otra página principal para «{p.producto}» (las demás llevan principal: false)")
        if p.principal:
            vistos.add(p.producto)
        elif not p.caso:
            errors.append(f"{name}: una página de caso concreto necesita «caso» (por ejemplo «Para autónomos»)")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p.slug):
            errors.append(f"{name}: el nombre del archivo solo puede llevar minúsculas, números y guiones")
        if not p.titulo or len(p.titulo) > 70:
            errors.append(f"{name}: el título debe tener entre 1 y 70 caracteres (tiene {len(p.titulo)})")
        if not p.h1:
            errors.append(f"{name}: falta el h1")
        if not 70 <= len(p.descripcion) <= 170:
            errors.append(f"{name}: la descripción tiene {len(p.descripcion)} caracteres (entre 70 y 170)")
        if not p.entradilla:
            errors.append(f"{name}: falta la entradilla")
        if not 2 <= len(p.puntos) <= 4:
            errors.append(f"{name}: pon entre 2 y 4 puntos")
        if p.actualizado is None:
            errors.append(f"{name}: falta la fecha «actualizado»")
        if len(p.faq) < 3:
            errors.append(f"{name}: pon al menos 3 preguntas frecuentes")
        for q in p.faq:
            if not isinstance(q, dict) or not q.get("pregunta") or not q.get("respuesta"):
                errors.append(f"{name}: cada pregunta frecuente necesita «pregunta» y «respuesta»")
        if not p.fuentes:
            errors.append(f"{name}: añade al menos una fuente")
        for f in p.fuentes:
            if not isinstance(f, dict) or not f.get("nombre") or not str(f.get("url", "")).startswith("https://"):
                errors.append(f"{name}: cada fuente necesita «nombre» y una «url» que empiece por https://")
        if len(re.findall(r"\w+", p.cuerpo)) < 400:
            errors.append(f"{name}: el texto es demasiado corto para posicionar (mínimo 400 palabras)")
        for destino in _ENLACE_NOTICIA.findall(p.cuerpo):
            if destino not in existentes:
                errors.append(f"{name}: enlaza a /noticias/{destino}/, que no existe")
            elif destino not in publicados:
                errors.append(f"{name}: enlaza a /noticias/{destino}/, que aún no se ha publicado")
        for destino in _ENLACE_PAGINA.findall(p.cuerpo):
            if destino != "noticias" and destino not in paginas:
                errors.append(f"{name}: enlaza a /{destino}/, que no existe")
        if p.herramienta:
            h = p.herramienta
            if not all(str(h.get(k) or "").strip() for k in ("titulo", "texto", "boton", "enlace")):
                errors.append(f"{name}: «herramienta» necesita titulo, texto, boton y enlace")
            elif str(h["enlace"]).strip("/") not in paginas:
                errors.append(f"{name}: la herramienta enlaza a {h['enlace']}, que no existe")
        if p.portada and not all(str(p.portada.get(k) or "").strip() for k in ("etiqueta", "titulo", "texto", "boton")):
            errors.append(f"{name}: «portada» necesita etiqueta, titulo, texto y boton")
    for producto in {p.producto for p in productos if p.producto in PRODUCTOS} - vistos:
        errors.append(f"«{producto}» no tiene página principal (principal: true)")
    return errors


@dataclass
class Pagina:
    """Página institucional (por ejemplo, /correduria-de-seguros-mallorca/): content/paginas/*.md."""
    slug: str
    titulo: str
    h1: str
    descripcion: str
    entradilla: str
    cuerpo: str
    faq: list[dict] = field(default_factory=list)
    actualizado: date | None = None
    archivo: Path | None = None
    meta: dict = field(default_factory=dict)

    @property
    def url_path(self) -> str:
        return f"{self.slug}/"

    @property
    def html(self) -> str:
        return markdown.markdown(self.cuerpo, extensions=["tables", "sane_lists"], output_format="html")


def load_paginas(folder: Path) -> list[Pagina]:
    paginas = []
    for path in sorted(folder.glob("*.md")) if folder.exists() else []:
        m = _FRONT.match(path.read_text(encoding="utf-8"))
        if not m:
            raise ValueError(f"{path.name}: falta la cabecera entre líneas «---»")
        meta = yaml.safe_load(m.group(1)) or {}
        paginas.append(Pagina(
            slug=path.stem, titulo=str(meta.get("titulo", "")).strip(), h1=str(meta.get("h1", "")).strip(),
            descripcion=" ".join(str(meta.get("descripcion", "")).split()),
            entradilla=" ".join(str(meta.get("entradilla", "")).split()),
            cuerpo=m.group(2).strip() + "\n", faq=list(meta.get("faq") or []),
            actualizado=_as_date(meta.get("actualizado")), archivo=path, meta=meta))
    return paginas


def validate_paginas(paginas: list[Pagina], slugs_validos: set[str]) -> list[str]:
    errors: list[str] = []
    for p in paginas:
        name = p.archivo.name if p.archivo else p.slug
        if not p.titulo or len(p.titulo) > 70:
            errors.append(f"{name}: el título debe tener entre 1 y 70 caracteres (tiene {len(p.titulo)})")
        if not p.h1 or not p.entradilla or p.actualizado is None:
            errors.append(f"{name}: faltan h1, entradilla o la fecha «actualizado»")
        if not 70 <= len(p.descripcion) <= 170:
            errors.append(f"{name}: la descripción tiene {len(p.descripcion)} caracteres (entre 70 y 170)")
        if len(re.findall(r"\w+", p.cuerpo)) < 250:
            errors.append(f"{name}: el texto es demasiado corto (mínimo 250 palabras)")
        for destino in _ENLACE_PAGINA.findall(p.cuerpo):
            if destino not in slugs_validos:
                errors.append(f"{name}: enlaza a /{destino}/, que no existe o aún no se ha publicado")
        for q in p.faq:
            if not isinstance(q, dict) or not q.get("pregunta") or not q.get("respuesta"):
                errors.append(f"{name}: cada pregunta frecuente necesita «pregunta» y «respuesta»")
    return errors
