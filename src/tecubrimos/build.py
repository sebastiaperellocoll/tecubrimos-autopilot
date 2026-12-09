"""Construye la carpeta dist/: web de enlace (link en bio) + imágenes y vídeos de cada pieza.

dist/ se publica tal cual (GitHub Pages u otro alojamiento estático) y sus URL son las que
Instagram descarga al publicar.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import Settings, load_yaml
from .content import Post, load_posts, validate_posts
from .links import portal_url
from .render import Renderer


def site_links(brand: dict) -> dict:
    return {
        key: portal_url(brand, key, content="landing", medium="web",
                        source=brand.get("utm", {}).get("campaign_prefix", "web"))
        for key in ("salud", "vida", "decesos", "cita", "general")
    }


def build_site(settings: Settings, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(str(settings.site_dir)), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("index.html.j2").render(brand=settings.brand, links=site_links(settings.brand),
                                                     now_year=date.today().year)
    (out / "index.html").write_text(html, encoding="utf-8")
    assets = out / "assets"
    (assets / "fonts").mkdir(parents=True, exist_ok=True)
    brand_dir = settings.root / "brand"
    for name in ("logo.svg", "logo-cream.svg", "symbol.svg"):
        shutil.copy2(brand_dir / name, assets / name)
    for font in settings.fonts_dir.glob("*.woff2"):
        shutil.copy2(font, assets / "fonts" / font.name)
    for lic in settings.fonts_dir.glob("OFL-*.txt"):
        shutil.copy2(lic, assets / "fonts" / lic.name)
    if (settings.site_dir / "assets").exists():
        for f in (settings.site_dir / "assets").iterdir():
            if f.is_file():
                shutil.copy2(f, assets / f.name)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /media/\n", encoding="utf-8")
    # Dominio propio para GitHub Pages (rama gh-pages): el archivo CNAME lo configura solo.
    host = urlparse(str(settings.brand.get("marca", {}).get("web") or "")).hostname or ""
    if host and not host.endswith(".github.io"):
        (out / "CNAME").write_text(host + "\n", encoding="utf-8")
    return out / "index.html"


def render_og(settings: Settings, out: Path) -> Path:
    """Imagen para compartir la web (1200×630)."""
    from playwright.sync_api import sync_playwright

    logo = (settings.root / "brand" / "logo-cream.svg").read_text(encoding="utf-8")
    fonts = settings.fonts_dir.resolve().as_uri()
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: 'Fraunces'; src: url('{fonts}/fraunces-latin-full-normal.woff2'); font-weight: 100 900; }}
@font-face {{ font-family: 'Fraunces'; font-style: italic; src: url('{fonts}/fraunces-latin-full-italic.woff2'); font-weight: 100 900; }}
@font-face {{ font-family: 'Inter'; src: url('{fonts}/inter-latin-opsz-normal.woff2'); font-weight: 100 900; }}
body {{ margin:0; width:1200px; height:630px; background:#1C2431; color:#FBF5EC; font-family:Inter; position:relative; overflow:hidden; }}
.g {{ position:absolute; width:700px; height:700px; right:-220px; top:-260px; border-radius:50%;
  background: radial-gradient(circle at 40% 40%, rgba(242,177,76,.5), rgba(226,100,58,.22) 45%, rgba(226,100,58,0) 70%); }}
.w {{ position:absolute; left:80px; top:80px; right:80px; bottom:70px; display:flex; flex-direction:column; }}
.w svg {{ height:78px; width:auto; align-self:flex-start; }}
h1 {{ font-family:Fraunces; font-weight:600; font-size:76px; line-height:1.02; margin:auto 0 18px; letter-spacing:-.02em; font-variation-settings:"SOFT" 100, "opsz" 144; }}
h1 em {{ color:#F2B14C; font-weight:560; }}
p {{ font-size:26px; margin:0; color:rgba(251,245,236,.82); }}
</style></head><body><div class="g"></div><div class="w">{logo}
<h1>¿Salud, vida o decesos?<br><em>Te cubrimos.</em></h1>
<p>Una marca de {settings.brand['empresa']['razon_social']}</p></div></body></html>"""
    tmp = settings.root / "build" / "_html" / "og.html"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(html, encoding="utf-8")
    target = out / "assets" / "og.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630})
        page.goto(tmp.resolve().as_uri())
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(150)
        png = target.with_suffix(".png")
        page.screenshot(path=str(png))
        browser.close()
    from .render import to_jpeg

    to_jpeg(png, target, quality=88)
    png.unlink()
    return target


def _digest(post: Post, settings: Settings) -> str:
    """Huella del contenido + plantillas: si no cambia, no hace falta volver a renderizar."""
    h = hashlib.sha256()
    h.update(json.dumps(post.raw, sort_keys=True, ensure_ascii=False, default=str).encode())
    for f in sorted(settings.templates_dir.glob("*")):
        h.update(f.read_bytes())
    h.update((settings.root / "config" / "brand.yaml").read_bytes())
    return h.hexdigest()[:16]


def build_media(settings: Settings, out: Path, only: list[str] | None = None, limit: int | None = None,
                make_video: bool = True, cache_dir: Path | None = None) -> dict:
    posts = load_posts(settings.content_file)
    hashtags = load_yaml(settings.hashtags_file)
    errors = validate_posts(posts, hashtags)
    if errors:
        raise ValueError("Hay errores en content/posts.yaml:\n  - " + "\n  - ".join(errors))
    if only:
        posts = [p for p in posts if p.id in set(only)]
    if limit:
        posts = posts[:limit]
    media_root = out / "media"
    media_root.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"posts": {}}
    warnings: list[str] = []
    cache_dir = Path(cache_dir) if cache_dir else None
    with Renderer(settings) as renderer:
        for post in posts:
            digest = _digest(post, settings)
            cached = cache_dir / post.id if cache_dir else None
            if cached and (cached / ".digest").exists() and (cached / ".digest").read_text() == digest:
                shutil.copytree(cached, media_root / post.id, dirs_exist_ok=True)
                files = sorted(f.name for f in (media_root / post.id).iterdir() if not f.name.startswith("."))
                manifest["posts"][post.id] = {"formato": post.formato, "files": files, "digest": digest, "cache": True}
                continue
            res = renderer.render_post(post, media_root, make_video=make_video)
            warnings += res.warnings or []
            (media_root / post.id / ".digest").write_text(digest)
            if cached:
                shutil.copytree(media_root / post.id, cached, dirs_exist_ok=True)
            files = sorted(f.name for f in (media_root / post.id).iterdir() if not f.name.startswith("."))
            manifest["posts"][post.id] = {"formato": post.formato, "files": files, "digest": digest}
            print(f"  ✓ {post.id} ({post.formato}, {len(post.slides)} diapositiva/s)")
    (media_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"posts": len(manifest["posts"]), "warnings": warnings}
