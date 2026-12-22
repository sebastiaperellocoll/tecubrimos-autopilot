import json
import re
from datetime import date

import pytest

from tecubrimos.articles import load_articles
from tecubrimos.build import articles_dir, build_site, form_settings, otras_paginas, paginas_dir, productos_dir
from tecubrimos.productos import (PAGINAS_FIJAS, load_paginas, load_producto, load_productos, validate_paginas,
                                  validate_productos)

HOY = date(2026, 12, 10)
CUERPO = " ".join(["palabra"] * 420)


def _escribe(folder, nombre="seguro-de-salud.md", *, producto="salud", descripcion=None, faq=None, cuerpo=CUERPO):
    descripcion = descripcion if descripcion is not None else "Una descripción de prueba con la longitud justa para pasar la validación."
    faq = faq if faq is not None else [("¿Uno?", "Sí."), ("¿Dos?", "Sí."), ("¿Tres?", "Sí.")]
    preguntas = "\n".join(f'  - pregunta: "{q}"\n    respuesta: "{r}"' for q, r in faq)
    texto = (f'---\nproducto: {producto}\ntitulo: "Seguro de prueba"\nh1: "Seguro de prueba"\n'
             f'descripcion: "{descripcion}"\nentradilla: "Entradilla."\npuntos: ["Uno", "Dos"]\nactualizado: 2026-12-10\n'
             f'faq:\n{preguntas}\nfuentes:\n  - nombre: "BOE"\n    url: "https://www.boe.es/"\n---\n{cuerpo}\n')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / nombre).write_text(texto, encoding="utf-8")
    return folder / nombre


def test_real_product_pages_are_valid(settings):
    productos = load_productos(productos_dir(settings))
    assert [p.slug for p in productos if p.principal] == [
        "seguro-de-salud", "seguro-de-vida", "seguro-de-decesos", "seguro-de-baja-laboral"]
    assert {p.slug for p in productos if not p.principal} >= {
        "seguro-de-salud-autonomos", "seguro-de-salud-empresas", "seguro-de-vida-hipoteca"}
    otras = otras_paginas(settings)
    assert validate_productos(productos, load_articles(articles_dir(settings)), HOY, otras_paginas=otras) == []
    validos = {p.slug for p in productos} | otras | PAGINAS_FIJAS
    assert validate_paginas(load_paginas(paginas_dir(settings)), validos) == []


def test_slug_comes_from_filename(tmp_path):
    p = load_producto(_escribe(tmp_path))
    assert p.slug == "seguro-de-salud"
    assert p.url_path == "seguro-de-salud/"


def test_validation_catches_common_mistakes(tmp_path, settings):
    articulos = load_articles(articles_dir(settings))
    _escribe(tmp_path, "a.md", producto="coche", descripcion="Corta", faq=[("¿Uno?", "Sí.")],
             cuerpo=CUERPO + "\n\nVer [carencias](/noticias/carencias-seguro-salud/), [x](/noticias/no-existe/) y [y](/pagina-rara/).")
    errores = "\n".join(validate_productos(load_productos(tmp_path), articulos, HOY))
    assert "producto «coche» desconocido" in errores
    assert "la descripción tiene 5 caracteres" in errores
    assert "al menos 3 preguntas frecuentes" in errores
    assert "/noticias/carencias-seguro-salud/, que aún no se ha publicado" in errores
    assert "/noticias/no-existe/, que no existe" in errores
    assert "enlaza a /pagina-rara/, que no existe" in errores


def test_form_settings(settings):
    brand = dict(settings.brand)
    brand["formulario"] = {"endpoint": "", "email": "info@servibroker.es"}
    brand["empresa"] = dict(brand["empresa"], whatsapp_e164="+34600111222")
    f = form_settings(brand)
    assert f == {"endpoint": "", "proveedor": "", "whatsapp": "34600111222", "email": "info@servibroker.es"}
    brand["formulario"] = {"endpoint": "http://inseguro.example/f"}
    with pytest.raises(ValueError):
        form_settings(brand)


def test_build_site_renders_product_pages_and_form(settings, tmp_path):
    out = tmp_path / "dist"
    build_site(settings, out, today=HOY)
    productos = load_productos(productos_dir(settings))
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    for p in productos:
        page = (out / p.url_path / "index.html").read_text(encoding="utf-8")
        assert f'<link rel="canonical" href="https://media.example.org/{p.url_path}">' in page
        assert f"<h1>{p.h1}</h1>" in page
        if p.principal:
            for s in [s for s in productos if s.producto == p.producto and not s.principal]:
                assert f'href="../{s.url_path}"' in page
        else:
            assert f'› {p.caso}</p>' in page
        assert 'id="pide-precio"' in page and f'<input type="hidden" name="producto" value="{p.producto}">' in page
        assert 'data-email="info@servibroker.es"' in page and 'name="privacidad"' in page
        if p.producto == "baja":
            # Sin tarificador online: todos los botones llevan a su formulario, con los campos de la baja.
            assert "utm_content=" not in page and "data-portal=" not in page and "Calcula tu precio online" not in page
            assert 'href="#precio">Pide tu precio' in page and 'name="profesion"' in page and 'name="subsidio"' in page
            assert 'name="personas"' not in page and 'name="capital"' not in page
        else:
            assert f"utm_content=pagina-{p.slug}" in page and f'data-portal="{p.producto}"' in page
            assert 'name="profesion"' not in page
        assert 'data-whatsapp="34971881159"' in page and "https://wa.me/34971881159?text=" in page
        tipos = []
        for bloque in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
            tipos += [g["@type"] for g in json.loads(bloque)["@graph"]]
        assert {"Service", "FAQPage", "InsuranceAgency", "BreadcrumbList"} <= set(tipos)
        assert f"https://media.example.org/{p.url_path}" in sitemap

    general = (out / "presupuesto" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, follow">' in general
    assert 'name="producto" value="salud" required' in general
    assert "/presupuesto/" not in sitemap
    # Un botón por producto (no uno por página: autónomos, empresas e hipoteca son del mismo producto)
    assert re.findall(r'class="btn btn-ghost" data-portal="(\w+)"', general) == ["salud", "vida", "decesos"]
    assert re.findall(r'name="producto" value="(\w+)"', general) == ["salud", "vida", "decesos", "baja"]
    assert 'data-solo="baja"' in general and "Seguro de baja laboral" in general
    assert "Salud para autónomos" in general and "Vida para tu hipoteca" in general

    portada = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="seguro-de-salud/"' in portada and 'href="presupuesto/"' in portada
    # La baja laboral: aviso bajo las tarjetas y en el menú (que en pantallas medianas se oculta)
    assert 'class="banner-calc banner-baja" href="seguro-de-baja-laboral/"' in portada
    assert 'class="menu-link menu-prod menu-baja" href="seguro-de-baja-laboral/"' in portada
    assert 'data-portal="salud"' in portada and "AXA, Adeslas" in portada and "Sanitas y Zurich" in portada
    assert "google-site-verification" not in portada


def test_search_console_code_goes_in_home(settings, tmp_path):
    settings.brand["seo"] = {"google_site_verification": "abc123"}
    build_site(settings, tmp_path / "dist", today=HOY)
    portada = (tmp_path / "dist" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="google-site-verification" content="abc123">' in portada


def test_case_pages_need_a_main_page_and_a_label(tmp_path, settings):
    articulos = load_articles(articles_dir(settings))
    _escribe(tmp_path, "seguro-de-salud-autonomos.md")
    texto = (tmp_path / "seguro-de-salud-autonomos.md").read_text(encoding="utf-8")
    (tmp_path / "seguro-de-salud-autonomos.md").write_text(texto.replace("producto: salud", "producto: salud\nprincipal: false"),
                                                           encoding="utf-8")
    errores = "\n".join(validate_productos(load_productos(tmp_path), articulos, HOY))
    assert "necesita «caso»" in errores
    assert "«salud» no tiene página principal" in errores


def test_about_page_404_and_sitemap(settings, tmp_path):
    out = tmp_path / "dist"
    build_site(settings, out, today=HOY)
    sobre = (out / "correduria-de-seguros-mallorca" / "index.html").read_text(encoding="utf-8")
    assert "IBS050MA" in sobre and "google.com/maps/search/?api=1&amp;query=Servibroker+Llub" in sobre
    assert '"@type": "AboutPage"' in sobre or '"AboutPage"' in sobre
    assert "correduria-de-seguros-mallorca/" in (out / "sitemap.xml").read_text(encoding="utf-8")
    error = (out / "404.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex">' in error and 'href="/seguro-de-salud/"' in error



BASES_PRUEBA = """---
titulo: "Bases de un sorteo de prueba"
h1: "Bases del sorteo de prueba"
descripcion: "Bases de un sorteo de prueba en Instagram: quién puede participar, cómo hacerlo, fechas, premio, entrega y protección de datos."
entradilla: "Sorteo gratuito de prueba."
actualizado: 2026-12-10
pieza: "hola-somos-tecubrimos"
aviso: "Sorteo de prueba en marcha."
aviso_enlace: "https://www.instagram.com/tecubrimosseguros/"
aviso_desde: "2026-12-14T13:30:00+01:00"
aviso_hasta: "2026-12-20T23:59:59+01:00"
---
## Bases

""" + ("Texto de las bases del sorteo de prueba con Servibroker Perelló como organizador. " * 30) + "\n"


def test_paginas_legales_y_aviso_en_portada(settings, tmp_path):
    from datetime import date

    from tecubrimos.build import avisos_portada, legal_dir
    from tecubrimos.content import load_posts
    from tecubrimos.productos import load_paginas

    legal_dir(settings).mkdir(parents=True, exist_ok=True)
    (legal_dir(settings) / "sorteo-prueba.md").write_text(BASES_PRUEBA, encoding="utf-8")
    out = tmp_path / "dist"
    build_site(settings, out, today=HOY)
    bases = (out / "sorteo-prueba" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, follow">' in bases and "Servibroker Perelló" in bases
    assert "sorteo-prueba" not in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert 'class="aviso"' in (out / "index.html").read_text(encoding="utf-8")

    legales = load_paginas(legal_dir(settings))
    posts = load_posts(settings.content_file)
    avisos = avisos_portada(legales, posts, HOY)
    assert avisos and avisos[0]["bases"] == "sorteo-prueba/" and avisos[0]["desde"].startswith("2026-12-14T13:30")
    # si la pieza es un borrador, o ya pasó el último día, no hay aviso
    for p in posts:
        p.borrador = p.id == "hola-somos-tecubrimos"
    assert avisos_portada(legales, posts, HOY) == []
    for p in posts:
        p.borrador = False
    assert avisos_portada(legales, posts, date(2026, 12, 21)) == []
