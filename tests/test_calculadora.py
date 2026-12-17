"""Calculadora de la bonificación de la hipoteca (/calculadora-bonificacion-hipoteca/)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tecubrimos.build import build_site, herramientas_dir, otras_paginas, productos_dir
from tecubrimos.productos import PAGINAS_FIJAS, load_paginas, load_productos, validate_productos

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "site" / "assets" / "calculadora-hipoteca.js"
SLUG = "calculadora-bonificacion-hipoteca"


def test_la_calculadora_se_publica_y_se_enlaza(settings, tmp_path):
    out = tmp_path / "dist"
    build_site(settings, out)
    page = (out / SLUG / "index.html").read_text(encoding="utf-8")
    assert f'<link rel="canonical" href="https://media.example.org/{SLUG}/">' in page
    grafo = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)][0]["@graph"]
    tipos = {n["@type"] for n in grafo}
    assert {"WebApplication", "FAQPage", "BreadcrumbList", "InsuranceAgency"} <= tipos
    assert 'id="calculadora"' in page and 'id="resultado"' in page and 'id="t-producto"' in page
    assert "assets/calculadora-hipoteca.js" in page and (out / "assets" / "calculadora-hipoteca.js").exists()
    assert "<em>bonificación</em>" in page
    # El formulario de contacto sabe de dónde viene la petición.
    assert 'name="asunto" value="Hola, quiero revisar los seguros de mi hipoteca."' in page
    assert 'href="#resultado"' in page  # botón flotante del móvil

    assert f"/{SLUG}/</loc>" in (out / "sitemap.xml").read_text(encoding="utf-8")
    assert f'href="{SLUG}/"' in (out / "index.html").read_text(encoding="utf-8")            # aviso en la portada
    vida = (out / "seguro-de-vida-hipoteca" / "index.html").read_text(encoding="utf-8")
    assert f'class="p-herramienta" href="../{SLUG}/"' in vida and f'href="/{SLUG}/"' in vida
    assert f'href="../{SLUG}/">Calculadora de la hipoteca</a>' in (out / "presupuesto" / "index.html").read_text(encoding="utf-8")


def test_telefono_nuevo_en_toda_la_web(settings, tmp_path):
    out = tmp_path / "dist"
    build_site(settings, out)
    for html in out.rglob("*.html"):
        texto = html.read_text(encoding="utf-8")
        assert "881142" not in texto.replace(" ", ""), html
    portada = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="tel:+34971881159">Llamar 971 88 11 59</a>' in portada


def test_herramientas_validas_y_enlaces_comprobados(settings, tmp_path):
    herramientas = load_paginas(herramientas_dir(settings))
    assert [h.slug for h in herramientas] == [SLUG]
    assert SLUG in otras_paginas(settings) and SLUG not in PAGINAS_FIJAS
    productos = load_productos(productos_dir(settings))
    vida = next(p for p in productos if p.slug == "seguro-de-vida-hipoteca")
    assert vida.herramienta["enlace"] == f"/{SLUG}/"
    # Un enlace a una herramienta que no existe se detecta.
    vida.herramienta = dict(vida.herramienta, enlace="/calculadora-que-no-existe/")
    errores = validate_productos([vida] + [p for p in productos if p.slug != vida.slug], [], vida.actualizado,
                                 otras_paginas=otras_paginas(settings))
    assert any("calculadora-que-no-existe" in e for e in errores)


def _node(script: str):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node no está instalado")
    salida = subprocess.run([node, "-e", f"const c = require({json.dumps(str(JS))});\n{script}"],
                            capture_output=True, text=True, timeout=30)
    assert salida.returncode == 0, salida.stderr
    return json.loads(salida.stdout)


def test_numeros_a_la_espanola():
    r = _node("""console.log(JSON.stringify([
      ["150.000", "dinero"], ["1.250,50", "dinero"], ["35.50", "dinero"], ["35,5", "dinero"], ["120.000 €", "dinero"],
      ["2,75", "porcentaje"], ["2.75", "porcentaje"], ["1.000", "porcentaje"], ["240", "entero"], ["240,5", "entero"],
      ["abc", "dinero"], ["", "dinero"]].map(([t, k]) => c.leerNumero(t, k))));""")
    assert r[:9] == [150000, 1250.5, 35.5, 35.5, 120000, 2.75, 2.75, 1, 240]
    assert r[9:] == [None, None, None]  # NaN → null en JSON


def test_cuotas_y_veredicto():
    r = _node("""
      const base = {modo: "meses", capital: "150.000", meses: "300", tipoCon: "2,75", tipoSin: "3", periodo: "ano"};
      const gana = c.comparar({...base, seguros: [{nombre: "Vida", banco: "420", nuestro: "260"}, {nombre: "Hogar", banco: "310", nuestro: "220"}]});
      const pierde = c.comparar({...base, seguros: [{nombre: "Vida", banco: "300", nuestro: "250"}]});
      const umbral = c.comparar({...base, seguros: [{nombre: "Vida", banco: "420", nuestro: ""}]});
      const conCuota = c.comparar({...base, modo: "cuota", cuota: "691,97", seguros: []});
      const imposible = c.comparar({...base, modo: "cuota", cuota: "300", seguros: []});
      const mensual = c.comparar({...base, periodo: "mes", seguros: [{nombre: "Vida", banco: "35", nuestro: "21,67"}]});
      console.log(JSON.stringify({gana, pierde, umbral, conCuota, imposible, mensual,
        textos: c.textos(gana), wa: c.mensajeWhatsApp(gana, "https://tecubrimos.com/x"), form: c.resumenFormulario(gana)}));
    """)
    g = r["gana"]
    # Hipoteca de 150.000 € a 25 años: del 3,00 % al 2,75 % son unos 19 € al mes (ejemplo de la web).
    assert round(g["cuotaCon"], 2) == 691.97 and round(g["cuotaSin"], 2) == 711.32
    assert round(g["bonifMes"], 2) == 19.35 and round(g["bonifAno"]) == 232
    assert round(g["ahorroSegurosMes"], 2) == 20.83 and g["veredicto"] == "cambiar" and g["estado"] == "resultado"
    assert round(g["balanceTotal"]) == round(g["balanceMes"] * 300)
    assert r["pierde"]["veredicto"] == "banco" and round(r["pierde"]["maxNuestroAno"]) == 68
    assert r["umbral"]["estado"] == "umbral" and round(r["umbral"]["maxNuestroAno"]) == 188
    assert r["umbral"]["sinNuestro"][0]["nombre"] == "Vida"
    assert abs(r["conCuota"]["meses"] - 300) < 0.05
    assert r["imposible"]["estado"] == "vacio" and "no se acabaría de pagar" in r["imposible"]["errores"]["cuota"]
    assert round(r["mensual"]["segBancoMes"], 2) == 35 and r["mensual"]["periodo"] == "mes"
    assert r["textos"]["titulo"] == "Te sale a cuenta hacerlo con nosotros"
    assert "150.000\u00a0€" in r["wa"] and "https://tecubrimos.com/x" in r["wa"]
    assert len(r["form"]) <= 600 and "\u00a0" not in r["form"]


@pytest.mark.slow
def test_la_calculadora_funciona_en_el_navegador(settings, tmp_path):
    from playwright.sync_api import sync_playwright

    out = tmp_path / "dist"
    build_site(settings, out)
    errores = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.on("pageerror", lambda e: errores.append(str(e)))
        page.goto((out / SLUG / "index.html").as_uri())
        page.fill("#c-capital", "150000")
        page.fill("#c-meses", "300")
        page.fill("#c-tipo-con", "2,75")
        page.fill("#c-tipo-sin", "3")
        page.click("h1")
        assert page.input_value("#c-capital") == "150.000"
        assert page.inner_text('[data-salida="bonif-mes"]') == "19\u00a0€ al mes"
        filas = page.locator(".calc-producto")
        filas.nth(0).locator('[name="p_banco"]').fill("420")
        filas.nth(0).locator('[name="p_nuestro"]').fill("260")
        filas.nth(1).locator('[name="p_banco"]').fill("310")
        filas.nth(1).locator('[name="p_nuestro"]').fill("220")
        assert page.inner_text('[data-salida="cifra"]') == "Ahorras 1,48\u00a0€ al mes"
        assert "wa.me/34971881159?text=" in page.get_attribute('[data-accion="whatsapp"]', "href")
        page.click('[data-accion="llamar"]')
        assert page.input_value("#f-comentario").startswith("Calculadora de la hipoteca: capital pendiente 150.000 €")
        page.goto((out / SLUG / "index.html").as_uri() + "?capital=200000&meses=240&con=2.1&sin=2.6&seguro=Vida~650~380")
        assert page.locator(".calc-producto").count() == 1
        assert page.inner_text('[data-salida="cifra"]') == "Cambiar te costaría 26\u00a0€ al mes"
        browser.close()
    assert errores == []
