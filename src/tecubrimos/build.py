"""Construye la carpeta dist/: web de enlace (link en bio) + imágenes y vídeos de cada pieza.

dist/ se publica tal cual (GitHub Pages u otro alojamiento estático) y sus URL son las que
Instagram descarga al publicar.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from xml.sax.saxutils import escape as xml_escape

from .articles import Article, load_articles, published, related, today_madrid, validate_articles
from .config import Settings, load_yaml
from .content import Post, load_posts, validate_posts
from .links import portal_url, short_links, story_link
from .productos import (PAGINAS_FIJAS, Producto, casos, load_paginas, load_productos, principales,
                        validate_paginas, validate_productos)
from .render import Renderer

CTA_ARTICULO = {
    "salud": ("¿Buscas seguro de salud?", "Comparamos varias aseguradoras y te explicamos qué cubre cada póliza antes de que firmes.",
              "Calcula tu seguro de salud"),
    "vida": ("¿Quieres proteger a los tuyos?", "Te ayudamos a calcular el capital que necesitas y comparamos varias compañías.",
             "Calcula tu seguro de vida"),
    "decesos": ("¿Tienes el seguro de decesos al día?", "Revisamos la póliza que ya tienes o te buscamos una para toda la familia.",
                "Calcula tu seguro de decesos"),
    "general": ("¿Hablamos de tus seguros?", "Te explicamos tus opciones sin compromiso, con un asesor de verdad.",
                "Pide tu precio"),
}


def site_links(brand: dict) -> dict:
    return {
        key: portal_url(brand, key, content="landing", medium="web",
                        source=brand.get("utm", {}).get("campaign_prefix", "web"))
        for key in ("salud", "vida", "decesos", "cita", "general")
    }


def _calculadora(brand: dict, producto: str, contenido: str) -> str | None:
    """Enlace al tarificador online del producto (portal), con UTM para medir de dónde viene.
    None si el producto no tiene tarificador online (la baja laboral): entonces se pide precio con el
    formulario de su página."""
    if producto not in (brand.get("portal") or {}):
        return None
    return portal_url(brand, producto, content=contenido, medium="web",
                      source=brand.get("utm", {}).get("campaign_prefix", "web"))


def _destacar(texto: str) -> str:
    """«¿Te compensa la *bonificación*?» → HTML con <em> (el resto, escapado)."""
    import re
    from markupsafe import escape

    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", str(escape(texto)))


def _lista(nombres: list[str]) -> str:
    """«A, B y C»."""
    nombres = [str(n) for n in nombres if str(n).strip()]
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def articles_dir(settings: Settings) -> Path:
    return settings.root / "content" / "articulos"


def productos_dir(settings: Settings) -> Path:
    return settings.root / "content" / "productos"


def paginas_dir(settings: Settings) -> Path:
    return settings.root / "content" / "paginas"


def herramientas_dir(settings: Settings) -> Path:
    """Calculadoras y otras herramientas: texto y preguntas en Markdown, plantilla en site/<plantilla>.html.j2."""
    return settings.root / "content" / "herramientas"


def otras_paginas(settings: Settings) -> set[str]:
    """Páginas que pueden enlazarse desde los textos, además de las de producto y PAGINAS_FIJAS."""
    return {pg.slug for pg in load_paginas(paginas_dir(settings)) + load_paginas(herramientas_dir(settings))}


def load_site_productos(settings: Settings, articulos: list[Article], today) -> list[Producto]:
    productos = load_productos(productos_dir(settings))
    errors = validate_productos(productos, articulos, today, otras_paginas=otras_paginas(settings))
    if errors:
        raise ValueError("Hay errores en content/productos:\n  - " + "\n  - ".join(errors))
    return productos


def form_settings(brand: dict) -> dict:
    """Destino del formulario «Pide tu precio» (config/brand.yaml → formulario)."""
    cfg = brand.get("formulario") or {}
    empresa = brand.get("empresa", {})
    endpoint = str(cfg.get("endpoint") or "").strip()
    if endpoint and not endpoint.startswith("https://"):
        raise ValueError("config/brand.yaml → formulario.endpoint debe empezar por https://")
    return {"endpoint": endpoint, "proveedor": str(cfg.get("proveedor") or "").strip(),
            "whatsapp": str(empresa.get("whatsapp_e164") or "").replace("+", "").strip(),
            "email": str(cfg.get("email") or empresa.get("email") or "").strip()}


def load_site_articles(settings: Settings) -> list[Article]:
    articles = load_articles(articles_dir(settings))
    errors = validate_articles(articles)
    if errors:
        raise ValueError("Hay errores en content/articulos:\n  - " + "\n  - ".join(errors))
    return articles


def _organizacion(settings: Settings, base: str) -> dict:
    import re

    empresa = settings.brand.get("empresa", {})
    org = {
        "@type": "InsuranceAgency",
        "@id": f"{base}/#organizacion",
        "name": "Te Cubrimos",
        "url": f"{base}/",
        "logo": f"{base}/assets/logo-512.png",
        "image": f"{base}/assets/og.jpg",
        "telephone": empresa.get("telefono_e164"),
        "email": empresa.get("email"),
        "parentOrganization": {"@type": "Organization", "name": empresa.get("razon_social")},
    }
    m = re.match(r"^(.*?) · (\d{5}) (.*?) \((.*?)\)$", str(empresa.get("domicilio", "")))
    if m:
        org["address"] = {"@type": "PostalAddress", "streetAddress": m.group(1), "postalCode": m.group(2),
                          "addressLocality": m.group(3), "addressRegion": m.group(4), "addressCountry": "ES"}
    if empresa.get("telefono_e164"):
        org["contactPoint"] = {"@type": "ContactPoint", "telephone": empresa["telefono_e164"],
                               "contactType": "customer service", "availableLanguage": ["es"]}
    usuario = settings.brand.get("marca", {}).get("instagram_usuario")
    if usuario:
        org["sameAs"] = [f"https://www.instagram.com/{usuario}/"]
    return org


def _migas(base: str, *items: tuple[str, str]) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": url} for i, (name, url) in enumerate(items)]}


def legal_dir(settings: Settings) -> Path:
    return settings.root / "content" / "legal"


def _iso(value) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value or "")


def avisos_portada(legales, posts: list[Post], today) -> list[dict]:
    """Avisos de la portada (p. ej. un sorteo en marcha): solo si su pieza existe y ya no es un borrador.

    El aviso se muestra en el navegador entre «aviso_desde» y «aviso_hasta» (hora con zona).
    """
    listas = {p.id for p in posts if not p.borrador}
    avisos = []
    for lg in legales:
        m = lg.meta
        if not m.get("aviso") or m.get("pieza") not in listas:
            continue
        hasta = _iso(m.get("aviso_hasta"))
        if hasta and date.fromisoformat(hasta[:10]) < today:
            continue
        avisos.append({"texto": str(m["aviso"]).strip(), "bases": lg.url_path,
                       "enlace": str(m.get("aviso_enlace") or ""), "desde": _iso(m.get("aviso_desde")), "hasta": hasta})
    return avisos


# Direcciones de la web que ningún enlace corto puede ocupar (carpetas que ya existen en dist/).
RUTAS_RESERVADAS = frozenset({"assets", "media", "noticias", "presupuesto", "sitemap", "robots"})


def enlaces_cortos_web(brand: dict, paginas: set[str]) -> dict[str, str]:
    """Enlaces cortos de config/brand.yaml comprobados contra la web: que no pisen ninguna página y que
    los que llevan a una página de la web lleven a una que existe."""
    enlaces = short_links(brand)
    errores = []
    for ruta, destino in enlaces.items():
        if ruta in paginas or ruta in RUTAS_RESERVADAS:
            errores.append(f"enlaces_cortos.{ruta}: ya hay una página de la web con esa dirección")
        if destino.startswith("/"):
            primero = destino[1:].split("?")[0].split("#")[0].split("/")[0]
            if primero not in paginas:
                errores.append(f"enlaces_cortos.{ruta}: la web no tiene la página «{primero}/»")
    if errores:
        raise ValueError("Hay errores en enlaces_cortos (config/brand.yaml):\n  - " + "\n  - ".join(errores))
    return enlaces


def pagina_redireccion(destino: str) -> str:
    """Página mínima que lleva al destino nada más abrirse (GitHub Pages no hace redirecciones)."""
    from html import escape

    d = escape(destino, quote=True)
    js = json.dumps(destino).replace("</", "<\\/")
    return (
        '<!doctype html>\n<html lang="es"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        "<title>Te Cubrimos</title>\n"
        '<meta name="robots" content="noindex,follow">\n'
        f'<meta http-equiv="refresh" content="0; url={d}">\n'
        f"<script>location.replace({js});</script>\n"
        "<style>body{font:18px/1.5 system-ui,-apple-system,sans-serif;background:#FBF5EC;color:#1C2431;"
        "display:grid;place-items:center;min-height:90vh;margin:0;padding:0 24px;text-align:center}"
        "a{color:#B7471F;font-weight:600}</style>\n"
        f'</head><body><p>Un momento, te llevamos…<br><a href="{d}">Si no se abre, toca aquí</a></p></body></html>\n'
    )


def ofertas_portada(settings: Settings, today, paginas: set[str]) -> list[dict]:
    """Ofertas de content/ofertas.yaml que están en fecha hoy (las mismas que anuncian los reels)."""
    archivo = settings.root / "content" / "ofertas.yaml"
    if not archivo.exists():
        return []
    datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
    errores, activas = [], []
    for i, o in enumerate(datos.get("ofertas") or []):
        nombre = f"ofertas.yaml, oferta {o.get('id') or i + 1}"
        faltan = [k for k in ("id", "titulo", "texto", "boton", "enlace") if not str(o.get(k) or "").strip()]
        if faltan:
            errores.append(f"{nombre}: falta {', '.join(faltan)}")
            continue
        enlace = str(o["enlace"]).strip()
        destino = enlace.split("?")[0].split("#")[0].strip("/").split("/")[0]
        if enlace.startswith(("/", "http")) or destino not in paginas:
            errores.append(f"{nombre}: «enlace» debe ser una ruta de la web sin barra inicial (presupuesto/…); "
                           f"«{destino}» no es una página")
            continue
        desde, hasta = (o.get(k) for k in ("desde", "hasta"))
        try:
            desde = date.fromisoformat(_iso(desde)[:10]) if desde else None
            hasta = date.fromisoformat(_iso(hasta)[:10]) if hasta else None
        except ValueError:
            errores.append(f"{nombre}: «desde» y «hasta» van como AAAA-MM-DD")
            continue
        if (desde and today < desde) or (hasta and today > hasta):
            continue
        activas.append({**{k: str(o.get(k) or "").strip() for k in ("id", "etiqueta", "titulo", "texto", "boton", "nota")},
                        "enlace": enlace, "hasta": f"{hasta.isoformat()}T23:59:59+01:00" if hasta else ""})
    if errores:
        raise ValueError("Hay errores en content/ofertas.yaml:\n  - " + "\n  - ".join(errores))
    return activas


def build_site(settings: Settings, out: Path, today=None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(str(settings.site_dir)), autoescape=select_autoescape(["html", "j2"]))
    brand = settings.brand
    base = settings.public_base_url or "https://tecubrimos.com"
    links = site_links(brand)
    today = today or today_madrid()
    todos = load_site_articles(settings)
    articulos = published(todos, today)
    productos = load_site_productos(settings, todos, today)
    org = _organizacion(settings, base)
    herramientas = load_paginas(herramientas_dir(settings))
    common = {"brand": brand, "links": links, "base_url": base, "now_year": today.year,
              "productos_nav": principales(productos), "paginas_pie": productos, "herramientas": herramientas,
              "form": form_settings(brand), "seo": brand.get("seo") or {},
              "aseguradoras": _lista(brand.get("empresa", {}).get("aseguradoras") or [])}
    por_producto = {pr.producto: pr for pr in principales(productos)}
    legales = load_paginas(legal_dir(settings))
    avisos = avisos_portada(legales, load_posts(settings.content_file), today)

    paginas_web = {pr.slug for pr in productos} | {h.slug for h in herramientas} | PAGINAS_FIJAS \
        | {pg.slug for pg in load_paginas(paginas_dir(settings))}
    ofertas = ofertas_portada(settings, today, paginas_web)
    html = env.get_template("index.html.j2").render(
        **common, root="", seccion="inicio", ultimas=articulos[:3], avisos=avisos, ofertas=ofertas,
        avisos_productos=[pr for pr in productos if pr.portada],
        schema={"@context": "https://schema.org", "@graph": [org]})
    (out / "index.html").write_text(html, encoding="utf-8")

    # Noticias: listado, un artículo por carpeta, sitemap y RSS.
    news_dir = out / "noticias"
    news_dir.mkdir(parents=True, exist_ok=True)
    listado = env.get_template("noticias.html.j2").render(
        **common, root="../", seccion="noticias", articulos=articulos,
        schema={"@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "name": "Noticias y guías de seguros", "url": f"{base}/noticias/",
             "inLanguage": "es-ES", "publisher": {"@id": org["@id"]}},
            org, _migas(base, ("Inicio", f"{base}/"), ("Noticias", f"{base}/noticias/"))]})
    (news_dir / "index.html").write_text(listado, encoding="utf-8")
    plantilla = env.get_template("articulo.html.j2")
    for a in articulos:
        url = f"{base}/{a.url_path}"
        titulo, texto, boton = CTA_ARTICULO[a.producto]
        if a.producto in por_producto:
            cta = {"titulo": titulo, "texto": texto, "boton": boton, "portal": a.producto,
                   "url": _calculadora(brand, a.producto, f"noticia-{a.slug}"),
                   "llamar": f"../../{por_producto[a.producto].url_path}?desde=noticia-{a.slug}#precio"}
        else:
            cta = {"titulo": titulo, "texto": texto, "boton": boton, "portal": None, "llamar": None,
                   "url": f"../../presupuesto/?desde=noticia-{a.slug}#precio"}
        schema = {"@context": "https://schema.org", "@graph": [
            {"@type": "NewsArticle" if a.tipo == "noticia" else "BlogPosting",
             "headline": a.titulo, "description": a.descripcion, "inLanguage": "es-ES",
             "datePublished": a.fecha.isoformat(), "dateModified": a.modificado.isoformat(),
             "mainEntityOfPage": url, "url": url, "image": [f"{url}og.jpg"], "articleSection": a.categoria_nombre,
             "author": {"@id": org["@id"]}, "publisher": {"@id": org["@id"]}},
            org, _migas(base, ("Inicio", f"{base}/"), ("Noticias", f"{base}/noticias/"), (a.titulo, url))]}
        page = plantilla.render(**common, root="../../", seccion="noticias", a=a, url=url, cta=cta,
                                relacionados=related(a, articulos), schema=schema, sticky_href=cta["url"],
                                sticky_portal=cta["portal"], sticky_label="Calcula tu precio" if cta["portal"] else None)
        target = news_dir / a.slug
        target.mkdir(parents=True, exist_ok=True)
        (target / "index.html").write_text(page, encoding="utf-8")
    # Páginas de producto (las que posicionan para «seguro de salud», «de vida», «de decesos»)
    plantilla = env.get_template("producto.html.j2")
    for pr in productos:
        url = f"{base}/{pr.url_path}"
        padre = None if pr.principal else por_producto.get(pr.producto)
        nombre = f"Seguro de {pr.nombre.lower()}" + ("" if pr.principal else f" {pr.caso.lower()}")
        servicio = {"@type": "Service", "@id": f"{url}#servicio", "name": nombre,
                    "serviceType": f"Seguro de {pr.nombre.lower()}", "description": pr.descripcion, "url": url,
                    "provider": {"@id": org["@id"]}, "areaServed": {"@type": "Country", "name": "España"}}
        faq = {"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q["pregunta"], "acceptedAnswer": {"@type": "Answer", "text": q["respuesta"]}}
            for q in pr.faq]}
        migas = [("Inicio", f"{base}/")]
        if padre:
            migas.append((f"Seguro de {pr.nombre.lower()}", f"{base}/{padre.url_path}"))
        migas.append((nombre if pr.principal else pr.caso, url))
        schema = {"@context": "https://schema.org", "@graph": [servicio, faq, org, _migas(base, *migas)]}
        guias = [a for a in articulos if a.categoria == pr.producto][:3]
        calculadora = _calculadora(brand, pr.producto, f"pagina-{pr.slug}")
        page = plantilla.render(**common, root="../", seccion=pr.producto, p=pr, url=url, schema=schema,
                                guias=guias, producto=pr.producto, calculadora=calculadora, padre=padre,
                                subpaginas=casos(productos, pr.producto) if pr.principal else [],
                                titulo_form=("¿Prefieres que <em>te llamemos</em>?" if calculadora
                                             else "Pide tu precio <em>sin compromiso</em>"),
                                lead_form="Déjanos tus datos y te llamamos con precios de varias aseguradoras. "
                                          "Es gratis y sin compromiso.",
                                sticky_href=calculadora or "#precio", sticky_portal=pr.producto if calculadora else None,
                                sticky_label="Calcula tu precio" if calculadora else "Pide tu precio")
        (out / pr.slug).mkdir(parents=True, exist_ok=True)
        (out / pr.slug / "index.html").write_text(page, encoding="utf-8")

    # Página general «Pide tu precio» (sin indexar: es solo el formulario)
    (out / "presupuesto").mkdir(parents=True, exist_ok=True)
    (out / "presupuesto" / "index.html").write_text(env.get_template("presupuesto.html.j2").render(
        **common, root="../", seccion="presupuesto", url=f"{base}/presupuesto/", productos=productos,
        calculadoras={pr.producto: _calculadora(brand, pr.producto, "presupuesto") for pr in productos
                      if _calculadora(brand, pr.producto, "presupuesto")},
        producto="", sticky_href="#precio"), encoding="utf-8")

    # Páginas institucionales (quiénes somos y oficinas)
    paginas = load_paginas(paginas_dir(settings))
    validos = {pr.slug for pr in productos} | {pg.slug for pg in paginas + herramientas} | PAGINAS_FIJAS
    errores = validate_paginas(paginas, validos)
    if errores:
        raise ValueError("Hay errores en content/paginas:\n  - " + "\n  - ".join(errores))
    oficinas = [{"nombre": nombre, "mapa": "https://www.google.com/maps/search/?api=1&query="
                 + quote_plus(f"Servibroker {nombre}, Mallorca")}
                for nombre in brand.get("empresa", {}).get("oficinas") or []]
    for pg in paginas:
        url = f"{base}/{pg.url_path}"
        schema = {"@context": "https://schema.org", "@graph": [
            {"@type": "AboutPage", "name": pg.titulo, "url": url, "about": {"@id": org["@id"]}, "inLanguage": "es-ES"},
            org, _migas(base, ("Inicio", f"{base}/"), (pg.titulo, url))]
            + ([{"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q["pregunta"], "acceptedAnswer": {"@type": "Answer", "text": q["respuesta"]}}
                for q in pg.faq]}] if pg.faq else [])}
        (out / pg.slug).mkdir(parents=True, exist_ok=True)
        (out / pg.slug / "index.html").write_text(env.get_template("pagina.html.j2").render(
            **common, root="../", seccion="quienes", pg=pg, url=url, schema=schema, oficinas=oficinas,
            producto="", sticky_href="../presupuesto/"), encoding="utf-8")

    # Herramientas (calculadora de la bonificación de la hipoteca…)
    errores = validate_paginas(herramientas, validos)
    for hr in herramientas:
        if not (settings.site_dir / f"{hr.meta.get('plantilla')}.html.j2").exists():
            errores.append(f"{hr.slug}.md: «plantilla» debe ser el nombre de una plantilla de site/ (sin .html.j2)")
    if errores:
        raise ValueError("Hay errores en content/herramientas:\n  - " + "\n  - ".join(errores))
    for hr in herramientas:
        url = f"{base}/{hr.url_path}"
        padre = hr.meta.get("padre") or None
        migas = [("Inicio", f"{base}/")] + ([(padre["nombre"], f"{base}/{padre['slug']}/")] if padre else []) + [(hr.titulo, url)]
        schema = {"@context": "https://schema.org", "@graph": [
            {"@type": "WebApplication", "name": hr.titulo, "url": url, "description": hr.descripcion,
             "applicationCategory": "FinanceApplication", "operatingSystem": "Cualquiera (navegador web)",
             "browserRequirements": "Requiere JavaScript", "inLanguage": "es-ES", "isAccessibleForFree": True,
             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"}, "provider": {"@id": org["@id"]}},
            org, _migas(base, *migas)]
            + ([{"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q["pregunta"], "acceptedAnswer": {"@type": "Answer", "text": q["respuesta"]}}
                for q in hr.faq]}] if hr.faq else [])}
        (out / hr.slug).mkdir(parents=True, exist_ok=True)
        (out / hr.slug / "index.html").write_text(env.get_template(f"{hr.meta['plantilla']}.html.j2").render(
            **common, root="../", seccion="herramienta", pg=hr, url=url, schema=schema, padre=padre,
            h1_html=_destacar(hr.h1), producto="vida",
            titulo_form="¿Lo revisamos <em>contigo</em>?",
            lead_form="Déjanos tus datos y te llamamos con el precio de unos seguros equivalentes a los de tu banco. "
                      "Es gratis y sin compromiso.",
            asunto_form="Hola, quiero revisar los seguros de mi hipoteca.",
            sticky_href="#resultado", sticky_label="Ver resultado"), encoding="utf-8")

    # Páginas legales (bases de sorteos…): sin indexar y fuera del sitemap.
    errores = validate_paginas(legales, validos | {lg.slug for lg in legales})
    if errores:
        raise ValueError("Hay errores en content/legal:\n  - " + "\n  - ".join(errores))
    for lg in legales:
        url = f"{base}/{lg.url_path}"
        schema = {"@context": "https://schema.org", "@graph": [
            {"@type": "WebPage", "name": lg.titulo, "url": url, "inLanguage": "es-ES", "publisher": {"@id": org["@id"]}},
            org, _migas(base, ("Inicio", f"{base}/"), (lg.titulo, url))]}
        (out / lg.slug).mkdir(parents=True, exist_ok=True)
        (out / lg.slug / "index.html").write_text(env.get_template("legal.html.j2").render(
            **common, root="../", seccion="legal", pg=lg, url=url, schema=schema,
            producto="", sticky_href="../presupuesto/"), encoding="utf-8")

    # Enlaces cortos (tecubrimos.com/salud…): los que salen escritos en las historias. Fuera del sitemap.
    for ruta, destino in enlaces_cortos_web(brand, validos | {lg.slug for lg in legales}).items():
        (out / ruta).mkdir(parents=True, exist_ok=True)
        (out / ruta / "index.html").write_text(pagina_redireccion(destino), encoding="utf-8")

    # Página de error 404 (GitHub Pages la sirve para cualquier dirección que no exista)
    (out / "404.html").write_text(env.get_template("404.html.j2").render(**common, root="/", seccion="404"),
                                  encoding="utf-8")

    _write_sitemap(out, base, articulos, today, productos, paginas + herramientas)
    _write_feed(news_dir, base, articulos)

    assets = out / "assets"
    (assets / "fonts").mkdir(parents=True, exist_ok=True)
    brand_dir = settings.root / "brand"
    for name in ("logo.svg", "logo-cream.svg", "symbol.svg"):
        shutil.copy2(brand_dir / name, assets / name)
    if (brand_dir / "avatar-instagram.png").exists():
        from PIL import Image

        Image.open(brand_dir / "avatar-instagram.png").convert("RGB").resize((512, 512)).save(assets / "logo-512.png")
    for font in settings.fonts_dir.glob("*.woff2"):
        shutil.copy2(font, assets / "fonts" / font.name)
    for lic in settings.fonts_dir.glob("OFL-*.txt"):
        shutil.copy2(lic, assets / "fonts" / lic.name)
    if (settings.site_dir / "assets").exists():
        for f in (settings.site_dir / "assets").iterdir():
            if f.is_file():
                shutil.copy2(f, assets / f.name)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nDisallow: /media/\n\nSitemap: {base}/sitemap.xml\n",
                                    encoding="utf-8")
    # Dominio propio para GitHub Pages (rama gh-pages): el archivo CNAME lo configura solo.
    host = urlparse(str(settings.brand.get("marca", {}).get("web") or "")).hostname or ""
    if host and not host.endswith(".github.io"):
        (out / "CNAME").write_text(host + "\n", encoding="utf-8")
    return out / "index.html"


def _write_sitemap(out: Path, base: str, articulos: list[Article], today, productos: list[Producto] = (),
                   paginas=()) -> None:
    ultima = max([a.modificado for a in articulos], default=today)
    urls = [(f"{base}/", ultima)]
    urls += [(f"{base}/{p.url_path}", p.actualizado) for p in productos]
    urls += [(f"{base}/{p.url_path}", p.actualizado) for p in paginas]
    urls += [(f"{base}/noticias/", ultima)]
    urls += [(f"{base}/{a.url_path}", a.modificado) for a in articulos]
    body = "".join(f"  <url><loc>{xml_escape(u)}</loc><lastmod>{d.isoformat()}</lastmod></url>\n" for u, d in urls)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + body + "</urlset>\n", encoding="utf-8")


def _write_feed(news_dir: Path, base: str, articulos: list[Article]) -> None:
    from email.utils import format_datetime
    from datetime import datetime, time, timezone

    def rfc(d):
        return format_datetime(datetime.combine(d, time(7, 0), tzinfo=timezone.utc))

    items = "".join(
        f"    <item><title>{xml_escape(a.titulo)}</title><link>{base}/{a.url_path}</link>"
        f"<guid>{base}/{a.url_path}</guid><pubDate>{rfc(a.fecha)}</pubDate>"
        f"<category>{xml_escape(a.categoria_nombre)}</category><description>{xml_escape(a.descripcion)}</description></item>\n"
        for a in articulos[:20])
    (news_dir / "feed.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>\n'
        f"    <title>Te Cubrimos · Noticias y guías de seguros</title><link>{base}/noticias/</link>\n"
        "    <description>Noticias y guías sobre seguros de salud, vida y decesos.</description><language>es-es</language>\n"
        + items + "</channel></rss>\n", encoding="utf-8")


def render_og(settings: Settings, out: Path, today=None) -> Path:
    """Imágenes para compartir (1200×630): la de la web y una por cada artículo publicado."""
    import html as htmlmod

    from playwright.sync_api import sync_playwright

    from .render import to_jpeg

    logo = (settings.root / "brand" / "logo-cream.svg").read_text(encoding="utf-8")
    fonts = settings.fonts_dir.resolve().as_uri()
    razon = settings.brand["empresa"]["razon_social"]
    jobs = [(out / "assets" / "og.jpg", "¿Salud, vida o decesos?<br><em>Te cubrimos.</em>", f"Una marca de {razon}", 76)]
    for pr in load_productos(productos_dir(settings)):
        jobs.append((out / pr.slug / "og.jpg", htmlmod.escape(pr.h1),
                     "Compara varias aseguradoras · Pide tu precio · tecubrimos.com", 64 if len(pr.h1) <= 50 else 56))
    for a in published(load_site_articles(settings), today or today_madrid()):
        size = 64 if len(a.titulo) <= 50 else 56 if len(a.titulo) <= 72 else 50
        jobs.append((out / "noticias" / a.slug / "og.jpg", htmlmod.escape(a.titulo),
                     f"{a.categoria_nombre} · {a.tipo_nombre} · tecubrimos.com", size))
    tmp = settings.root / "build" / "_html" / "og.html"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630})
        for target, titulo, pie, size in jobs:
            html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: 'Fraunces'; src: url('{fonts}/fraunces-latin-full-normal.woff2'); font-weight: 100 900; }}
@font-face {{ font-family: 'Fraunces'; font-style: italic; src: url('{fonts}/fraunces-latin-full-italic.woff2'); font-weight: 100 900; }}
@font-face {{ font-family: 'Inter'; src: url('{fonts}/inter-latin-opsz-normal.woff2'); font-weight: 100 900; }}
body {{ margin:0; width:1200px; height:630px; background:#1C2431; color:#FBF5EC; font-family:Inter; position:relative; overflow:hidden; }}
.g {{ position:absolute; width:700px; height:700px; right:-220px; top:-260px; border-radius:50%;
  background: radial-gradient(circle at 40% 40%, rgba(242,177,76,.5), rgba(226,100,58,.22) 45%, rgba(226,100,58,0) 70%); }}
.w {{ position:absolute; left:80px; top:80px; right:80px; bottom:70px; display:flex; flex-direction:column; }}
.w svg {{ height:78px; width:auto; align-self:flex-start; }}
h1 {{ font-family:Fraunces; font-weight:600; font-size:{size}px; line-height:1.06; margin:auto 0 18px; letter-spacing:-.02em; font-variation-settings:"SOFT" 100, "opsz" 144; }}
h1 em {{ color:#F2B14C; font-weight:560; }}
p {{ font-size:26px; margin:0; color:rgba(251,245,236,.82); }}
</style></head><body><div class="g"></div><div class="w">{logo}
<h1>{titulo}</h1>
<p>{pie}</p></div></body></html>"""
            tmp.write_text(html, encoding="utf-8")
            target.parent.mkdir(parents=True, exist_ok=True)
            page.goto(tmp.resolve().as_uri())
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(150)
            png = target.with_suffix(".png")
            page.screenshot(path=str(png))
            to_jpeg(png, target, quality=88)
            png.unlink()
        browser.close()
    return out / "assets" / "og.jpg"


# Plantillas que solo cuentan en la huella de las piezas que las usan: las demás no dependen de ellas, y
# así añadirlas o retocarlas no obliga a rehacer todas las piezas.
PLANTILLAS_PROPIAS = {"felicitacion.html.j2"}


def _digest(post: Post, settings: Settings, catalog: dict | None = None) -> str:
    """Huella del contenido + plantillas: si no cambia, no hace falta volver a renderizar.

    En los reels cuenta también el montaje de vídeo y los clips (y si ya están descargados: cuando un
    clip que faltaba llega, la pieza se vuelve a generar con él).
    """
    from .clips import available, load_clips

    h = hashlib.sha256()
    h.update(json.dumps(post.raw, sort_keys=True, ensure_ascii=False, default=str).encode())
    usadas = {f"{s.template}.html.j2" for s in post.slides}
    for f in sorted(settings.templates_dir.glob("*")):
        if f.name in PLANTILLAS_PROPIAS and f.name not in usadas:
            continue
        h.update(f.read_bytes())
    h.update((settings.root / "config" / "brand.yaml").read_bytes())
    h.update((Path(__file__).parent / "render.py").read_bytes())
    if post.formato == "reel":
        h.update((Path(__file__).parent / "video.py").read_bytes())
        h.update(json.dumps(story_link(post, settings.brand) or {}, sort_keys=True).encode())   # su historia
        clip_ids = [str(s.data["clip"]) for s in post.slides if s.data.get("clip")]
        if clip_ids:
            catalog = catalog if catalog is not None else load_clips(settings)
            for cid in clip_ids:
                clip = catalog.get(cid)
                h.update((clip.fingerprint() if clip else f"?{cid}").encode())
                h.update(b"1" if clip and available(settings, clip) else b"0")
    return h.hexdigest()[:16]


def build_media(settings: Settings, out: Path, only: list[str] | None = None, limit: int | None = None,
                make_video: bool = True, cache_dir: Path | None = None) -> dict:
    from .clips import load_clips, validate_clips

    from . import felicitaciones

    # La cola y las felicitaciones de los próximos meses (sus vídeos quedan hechos mucho antes del día;
    # las de hace más de 2 días ya no hacen falta).
    hoy = felicitaciones.hoy_madrid()
    posts = load_posts(settings.content_file) + [
        p for p in felicitaciones.proximas(settings.content_file, hoy) if p.fecha_fija >= hoy - timedelta(days=2)]
    hashtags = load_yaml(settings.hashtags_file)
    catalog = load_clips(settings)
    errors = validate_posts(posts, hashtags, clips=catalog) + validate_clips(catalog)
    if errors:
        raise ValueError("Hay errores en content/posts.yaml o content/felicitaciones.yaml:\n  - " + "\n  - ".join(errors))
    if only:
        posts = [p for p in posts if p.id in set(only)]
    if limit:
        posts = posts[:limit]
    media_root = out / "media"
    media_root.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"posts": {}}
    warnings: list[str] = []
    notes: list[str] = []
    cache_dir = Path(cache_dir) if cache_dir else None
    with Renderer(settings) as renderer:
        for post in posts:
            digest = _digest(post, settings, catalog)
            cached = cache_dir / post.id if cache_dir else None
            if cached and (cached / ".digest").exists() and (cached / ".digest").read_text() == digest:
                shutil.copytree(cached, media_root / post.id, dirs_exist_ok=True)
                files = sorted(f.name for f in (media_root / post.id).iterdir() if not f.name.startswith("."))
                manifest["posts"][post.id] = {"formato": post.formato, "files": files, "digest": digest, "cache": True}
                continue
            res = renderer.render_post(post, media_root, make_video=make_video)
            warnings += res.warnings or []
            notes += res.notes or []
            (media_root / post.id / ".digest").write_text(digest)
            if cached:
                shutil.copytree(media_root / post.id, cached, dirs_exist_ok=True)
            files = sorted(f.name for f in (media_root / post.id).iterdir() if not f.name.startswith("."))
            manifest["posts"][post.id] = {"formato": post.formato, "files": files, "digest": digest}
            print(f"  ✓ {post.id} ({post.formato}, {len(post.slides)} diapositiva/s)")
    (media_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"posts": len(manifest["posts"]), "warnings": warnings, "notes": notes}
