import json
import re
from datetime import date
from xml.dom import minidom

from tecubrimos.articles import load_article, load_articles, published, validate_articles
from tecubrimos.build import articles_dir, build_site, herramientas_dir, paginas_dir, productos_dir
from tecubrimos.productos import load_paginas, load_productos

CUERPO = " ".join(["palabra"] * 260)


def _escribe(folder, nombre, *, fecha="2026-12-10", descripcion=None, fuentes=None, cuerpo=CUERPO,
             categoria="salud", tipo="guia", titulo="Un título de prueba"):
    descripcion = descripcion if descripcion is not None else "Una descripción de prueba con la longitud justa para pasar la validación."
    fuentes = fuentes if fuentes is not None else [{"nombre": "BOE", "url": "https://www.boe.es/"}]
    lineas = [f'  - nombre: "{f["nombre"]}"\n    url: "{f["url"]}"' for f in fuentes]
    texto = (f'---\ntitulo: "{titulo}"\nfecha: {fecha}\ncategoria: {categoria}\ntipo: {tipo}\n'
             f'descripcion: "{descripcion}"\nfuentes:\n' + "\n".join(lineas) + f"\n---\n{cuerpo}\n")
    path = folder / nombre
    path.write_text(texto, encoding="utf-8")
    return path


def test_real_articles_are_valid(settings):
    articulos = load_articles(articles_dir(settings))
    assert len(articulos) >= 10
    assert validate_articles(articulos) == []


def test_slug_and_date_come_from_filename(tmp_path):
    a = load_article(_escribe(tmp_path, "2027-01-05-mi-guia.md", fecha=""))
    assert a.slug == "mi-guia"
    assert a.fecha == date(2027, 1, 5)
    assert a.url_path == "noticias/mi-guia/"


def test_validation_catches_common_mistakes(tmp_path):
    _escribe(tmp_path, "2026-12-10-corta.md", descripcion="Muy corta", cuerpo="Solo unas palabras.")
    _escribe(tmp_path, "2026-12-10-sin-fuentes.md", fuentes=[])
    _escribe(tmp_path, "2026-12-10-http.md", fuentes=[{"nombre": "Web", "url": "http://ejemplo.es"}])
    _escribe(tmp_path, "2026-12-10-categoria.md", categoria="coche")
    errores = "\n".join(validate_articles(load_articles(tmp_path)))
    assert "descripción tiene 9 caracteres" in errores
    assert "demasiado corto" in errores
    assert "sin-fuentes.md: añade al menos una fuente" in errores
    assert "http.md: cada fuente necesita" in errores
    assert "categoría «coche» desconocida" in errores


def test_internal_links_must_exist_and_be_published_first(tmp_path):
    _escribe(tmp_path, "2026-12-20-futuro.md", fecha="2026-12-20")
    _escribe(tmp_path, "2026-12-10-enlaza.md",
             cuerpo=CUERPO + "\n\nVer [esto](/noticias/futuro/) y [aquello](/noticias/no-existe/).")
    errores = "\n".join(validate_articles(load_articles(tmp_path)))
    assert "/noticias/futuro/, que se publica más tarde (2026-12-20)" in errores
    assert "/noticias/no-existe/, que no existe" in errores


def test_published_only_includes_due_articles_newest_first(tmp_path):
    _escribe(tmp_path, "2026-12-10-uno.md", fecha="2026-12-10")
    _escribe(tmp_path, "2026-12-15-dos.md", fecha="2026-12-15")
    _escribe(tmp_path, "2026-12-20-tres.md", fecha="2026-12-20")
    articulos = load_articles(tmp_path)
    assert [a.slug for a in published(articulos, date(2026, 12, 15))] == ["dos", "uno"]
    assert published(articulos, date(2026, 12, 9)) == []


def test_build_site_publishes_news_by_date(settings, tmp_path):
    out = tmp_path / "dist"
    hoy = date(2026, 12, 10)
    build_site(settings, out, today=hoy)
    todos = load_articles(articles_dir(settings))
    hoy_pub = [a for a in todos if a.fecha <= hoy]
    futuros = [a for a in todos if a.fecha > hoy]
    assert hoy_pub and futuros

    for a in hoy_pub:
        page = (out / a.url_path / "index.html").read_text(encoding="utf-8")
        assert f'<link rel="canonical" href="https://media.example.org/{a.url_path}">' in page
        for bloque in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
            json.loads(bloque)
        assert f"?desde=noticia-{a.slug}#precio" in page
    for a in futuros:
        assert not (out / a.url_path).exists()

    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    minidom.parseString(sitemap)
    productos = load_productos(productos_dir(settings))
    paginas = load_paginas(paginas_dir(settings))
    herramientas = load_paginas(herramientas_dir(settings))
    assert herramientas
    assert sitemap.count("<url>") == len(hoy_pub) + 2 + len(productos) + len(paginas) + len(herramientas)
    assert all(a.slug not in sitemap for a in futuros)
    minidom.parse(str(out / "noticias" / "feed.xml"))
    assert "Sitemap: https://media.example.org/sitemap.xml" in (out / "robots.txt").read_text()

    portada = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="noticias/"' in portada
    assert portada.count('class="news-card') == min(3, len(hoy_pub))

    # Al día siguiente de su fecha, el artículo programado aparece solo.
    siguiente = min(a.fecha for a in futuros)
    build_site(settings, out, today=siguiente)
    assert all((out / a.url_path / "index.html").exists() for a in todos if a.fecha <= siguiente)
