"""Renderizado de las piezas: plantillas HTML (Jinja2) → captura con Chromium (Playwright) → JPEG."""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, Undefined, select_autoescape
from markupsafe import Markup, escape
from PIL import Image

from .clips import available, load_clips
from .config import Settings
from .content import Post
from .links import story_link

DEFAULT_BG = {
    "portada": "claro",
    "dato": "oscuro",
    "lista": "claro",
    "mito": "arena",
    "frase": "color",
    "compara": "claro",
    "texto": "arena",
    "cta": "oscuro",
}
ALTERNATE = {"claro": "arena", "arena": "claro"}

_EM = re.compile(r"\*\*(.+?)\*\*|\*(.+?)\*", re.S)
_NBSP = re.compile(r"(\d)\s+(€|%|días|años|meses|M€|millones)")


def rich(text) -> Markup:
    """Texto seguro con mínimos formatos: *cursiva destacada*, **negrita** y saltos de línea."""
    if text is None:
        return Markup("")
    s = str(escape(str(text).strip()))
    s = _NBSP.sub("\\1\u00a0\\2", s)

    def repl(m: re.Match) -> str:
        if m.group(1) is not None:
            return f"<strong>{m.group(1)}</strong>"
        return f"<em>{m.group(2)}</em>"

    s = _EM.sub(repl, s)
    s = s.replace("\n", "<br>")
    return Markup(s)


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def theme_for(product: str, brand: dict) -> dict:
    p = brand["productos"][product]
    colors = brand["colores"]
    text = p["color"] if product != "marca" else colors["brasa_oscura"]
    return {
        "color": p["color"],
        "soft": p["color_suave"],
        "text": text,
        "glow": _hex_to_rgba(colors["brasa"] if product == "marca" else p["color"], 0.20),
    }


def backgrounds_for(post: Post) -> list[str]:
    bgs: list[str] = []
    for i, s in enumerate(post.slides):
        bg = s.background or DEFAULT_BG.get(s.template, "claro")
        if not s.background and bgs and bgs[-1] == bg and s.template in ("lista", "texto", "compara", "portada"):
            bg = ALTERNATE.get(bg, bg)
        bgs.append(bg)
    return bgs


class _Obj(dict):
    """Acceso por atributo a los campos de la diapositiva (s.titulo), con None si no existe."""

    def __getattr__(self, name):
        value = self.get(name)
        if isinstance(value, dict):
            return _Obj(value)
        return value


class _LenientUndefined(Undefined):
    def __bool__(self):
        return False

    def __str__(self):
        return ""


@dataclass
class RenderResult:
    post_id: str
    images: list[Path]          # JPEG listos para Instagram (en orden)
    video: Path | None = None   # MP4 si es un reel
    story: Path | None = None   # MP4 de la historia (el reel con el enlace corto escrito) si va a historias
    cover: Path | None = None   # portada del reel
    warnings: list[str] | None = None   # problemas que hay que corregir (texto que no cabe…)
    notes: list[str] | None = None      # avisos informativos (p. ej. falta un vídeo y se usa el fondo de marca)


class Renderer:
    """Uso:
        with Renderer(settings) as r:
            r.render_post(post, out_dir)
    """

    def __init__(self, settings: Settings, work_dir: Path | None = None):
        self.settings = settings
        self.brand = settings.brand
        self.work_dir = Path(work_dir or (settings.root / "build" / "_html"))
        self.env = Environment(
            loader=FileSystemLoader(str(settings.templates_dir)),
            autoescape=select_autoescape(["html", "j2"]),
            undefined=_LenientUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.filters["rich"] = rich
        brand_dir = settings.root / "brand"
        self.logo_dark = _inline_svg(brand_dir / "logo.svg")
        self.logo_light = _inline_svg(brand_dir / "logo-cream.svg")
        self.clip_catalog = load_clips(settings)
        self._pw = None
        self._browser = None
        self._page = None

    # ── Ciclo de vida del navegador ────────────────────────────
    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._page = self._browser.new_page(device_scale_factor=1)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *exc):
        try:
            if self._browser:
                self._browser.close()
        finally:
            if self._pw:
                self._pw.stop()

    # ── HTML ──────────────────────────────────────────────────
    def slide_html(self, post: Post, index: int, bg: str, con_video: bool = False,
                   historia: dict | None = None) -> str:
        """HTML de una diapositiva. Con `historia` (ver links.story_link) es la versión para historias:
        el enlace corto va arriba en lugar del producto y, en el cierre, en el botón."""
        slide = post.slides[index]
        dark = bg in ("oscuro", "color", "video")
        product = post.producto
        pill = None
        if product != "marca":
            pill = self.brand["productos"][product]["nombre"]
        data = dict(slide.data)
        if historia:
            pill = historia["texto"]
            if slide.template == "cta" and index == len(post.slides) - 1:
                data["boton"] = historia["texto"]
                if historia.get("pista"):
                    data["pista"] = historia["pista"]
        tpl = self.env.get_template(f"{slide.template}.html.j2")
        return tpl.render(
            post=post,
            slide=slide,
            s=_Obj(data),
            brand=self.brand,
            theme=theme_for(product, self.brand),
            bg=bg,
            fmt="vertical" if post.is_vertical else "feed",
            index=index + 1,
            total=len(post.slides) if post.formato == "carrusel" else 1,
            pill=pill,
            pill_url=bool(historia),
            logo=Markup(self.logo_light if dark else self.logo_dark),
            legal=self.brand["legal"]["pie_imagen"],
            fonts=self.settings.fonts_dir.resolve().as_uri(),
            con_video=con_video,
        )

    # ── Captura ───────────────────────────────────────────────
    def _shoot(self, html: str, size: tuple[int, int], png_path: Path, transparent: bool = False) -> bool:
        assert self._page is not None, "Usa Renderer dentro de un bloque «with»"
        w, h = size
        html_path = self.work_dir / (png_path.parent.name + "-" + png_path.stem + ".html")
        html_path.write_text(html, encoding="utf-8")
        self._page.set_viewport_size({"width": w, "height": h})
        self._page.goto(html_path.resolve().as_uri())
        self._page.wait_for_selector('body[data-ready="1"]', timeout=20000)
        overflow = self._page.get_attribute("body", "data-overflow") == "1"
        png_path.parent.mkdir(parents=True, exist_ok=True)
        self._page.screenshot(path=str(png_path), full_page=False, omit_background=transparent)
        return not overflow

    def clip_specs(self, post: Post) -> tuple[list, list[str]]:
        """Vídeo de fondo de cada diapositiva (solo reels) y avisos si falta alguno."""
        from .video import ClipSpec

        specs: list = []
        notes: list[str] = []
        for i, s in enumerate(post.slides):
            spec = None
            cid = s.data.get("clip")
            if cid and post.formato == "reel":
                clip = self.clip_catalog.get(str(cid))
                path = available(self.settings, clip) if clip else None
                if path:
                    spec = ClipSpec(path=path, start=clip.inicio, encuadre=clip.encuadre)
                else:
                    notes.append(f"[{post.id}] diapositiva {i + 1}: no está el vídeo «{cid}»; sale con el fondo de marca")
            specs.append(spec)
        return specs, notes

    def _render_story(self, post: Post, out_dir: Path, bgs: list[str], specs: list, durations: list[float],
                      historia: dict, warnings: list[str]) -> Path:
        """historia.mp4: el mismo montaje que el reel, con el enlace corto escrito (la API de Instagram no
        deja poner la pegatina de enlace) y el cierre un poco más largo para que dé tiempo a apuntarlo."""
        from .video import make_reel

        tmp = out_dir / "_historia"
        tmp.mkdir(parents=True, exist_ok=True)
        pngs: list[Path] = []
        try:
            for i in range(len(post.slides)):
                png = tmp / f"{i + 1:02d}.png"
                html = self.slide_html(post, i, bgs[i], con_video=any(specs), historia=historia)
                if not self._shoot(html, post.size, png, transparent=bgs[i] == "video"):
                    warnings.append(f"[{post.id}] historia: la diapositiva {i + 1} no cabe ni reduciendo el texto")
                pngs.append(png)
            extra = float((self.brand.get("historias") or {}).get("segundos_cierre_extra") or 0)
            durs = list(durations)
            if post.slides[-1].template == "cta":
                durs[-1] += extra
            story = out_dir / "historia.mp4"
            make_reel(pngs, story, clips=specs, durations=durs)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return story

    def render_post(self, post: Post, out_root: Path, make_video: bool = True) -> RenderResult:
        out_dir = Path(out_root) / post.id
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        warnings: list[str] = []
        bgs = backgrounds_for(post)
        specs, notes = self.clip_specs(post)
        bgs = ["video" if spec else bg for bg, spec in zip(bgs, specs)]
        pngs: list[Path] = []
        for i in range(len(post.slides)):
            png = out_dir / f"{i + 1:02d}.png"
            html = self.slide_html(post, i, bgs[i], con_video=any(specs))
            ok = self._shoot(html, post.size, png, transparent=bgs[i] == "video")
            if not ok:
                warnings.append(f"[{post.id}] la diapositiva {i + 1} no cabe ni reduciendo el texto: acórtalo")
            pngs.append(png)

        result = RenderResult(post_id=post.id, images=[], warnings=warnings, notes=notes)
        if post.formato == "reel":
            from .video import make_reel, still_frame

            # Fotogramas fijos (JPEG) de cada diapositiva: los de vídeo, con un fotograma real debajo
            stills: list[Path] = []
            for png, spec in zip(pngs, specs):
                if spec:
                    flat = png.with_name(png.stem + "-fijo.png")
                    still_frame(spec, png, flat)
                    stills.append(flat)
                else:
                    stills.append(png)
            cover = out_dir / "cover.jpg"
            to_jpeg(stills[0], cover)
            result.cover = cover
            if make_video:
                video = out_dir / "reel.mp4"
                durations = [reading_seconds(sl) for sl in post.slides]
                make_reel(pngs, video, clips=specs, durations=durations)
                result.video = video
                historia = story_link(post, self.brand)
                if historia:
                    result.story = self._render_story(post, out_dir, bgs, specs, durations, historia, warnings)
            result.images = [cover]
            # Conservamos los fotogramas como JPEG por si quieres revisarlos o reutilizarlos
            for png, still in zip(pngs, stills):
                to_jpeg(still, png.with_suffix(".jpg"))
                png.unlink()
                if still != png:
                    still.unlink()
        else:
            for p in pngs:
                jpg = p.with_suffix(".jpg")
                to_jpeg(p, jpg)
                p.unlink()
                result.images.append(jpg)
        return result


_TEXT_KEYS = ("etiqueta", "titulo", "subtitulo", "cuerpo", "texto", "frase", "mito", "realidad", "nota",
              "cifra", "unidad")


def slide_words(slide) -> int:
    """Palabras que hay que leer en una diapositiva (para calcular cuánto dura en un reel)."""
    parts: list[str] = []
    data = slide.data
    for key in _TEXT_KEYS:
        if isinstance(data.get(key), str):
            parts.append(data[key])
    parts += [str(x) for x in data.get("puntos") or []]
    for side in ("izquierda", "derecha"):
        if isinstance(data.get(side), dict):
            parts.append(str(data[side].get("titulo") or ""))
            parts += [str(x) for x in data[side].get("puntos") or []]
    return len(re.sub(r"[*_«»—]", " ", " ".join(parts)).split())


def reading_seconds(slide, base: float = 3.2, lead: float = 1.2, per_word: float = 0.25, cap: float = 7.0) -> float:
    """Segundos para leer una diapositiva sin prisa (unas 240 palabras por minuto), entre `base` y `cap`.
    El cierre (cta) dura lo de siempre: el botón y el teléfono no hace falta leerlos enteros."""
    if slide.template == "cta":
        return base
    return round(min(max(base, lead + per_word * slide_words(slide)), cap), 2)


def to_jpeg(png: Path, jpg: Path, quality: int = 92) -> Path:
    """Instagram solo acepta JPEG (máx. 8 MB)."""
    with Image.open(png) as im:
        im.convert("RGB").save(jpg, "JPEG", quality=quality, optimize=True, subsampling=0)
    return jpg


def _inline_svg(path: Path) -> str:
    svg = path.read_text(encoding="utf-8")
    svg = re.sub(r"<\?xml[^>]*>", "", svg)
    return svg.strip()
