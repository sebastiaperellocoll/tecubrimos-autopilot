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
      ["2,75", "porcentaje"], ["2.75", "porcentaje"], ["1.000", "porcentaje"], ["240", "entero"],
      ["0,20", "bonificacion"], ["20", "bonificacion"], ["10", "bonificacion"],
      ["240,5", "entero"], ["abc", "dinero"], ["", "dinero"]].map(([t, k]) => c.leerNumero(t, k))));""")
    assert r[:12] == [150000, 1250.5, 35.5, 35.5, 120000, 2.75, 2.75, 1, 240, 0.2, 0.2, 0.1]
    assert r[12:] == [None, None, None]  # NaN → null en JSON


def test_bonificacion_seguro_a_seguro():
    r = _node("""
      const base = {modo: "meses", capital: "150.000", meses: "300", tipo: "2,75", periodo: "ano"};
      const s = (b1, n1, b2, n2) => [{nombre: "Vida", banco: b1, bonif: "0,20", nuestro: n1}, {nombre: "Hogar", banco: b2, bonif: "10", nuestro: n2}];
      const quedarse = c.comparar({...base, seguros: s("420", "260", "310", "220")});
      const parcial = c.comparar({...base, seguros: s("600", "260", "310", "290")});
      const todo = c.comparar({...base, seguros: s("700", "260", "400", "220")});
      const umbral = c.comparar({...base, seguros: s("420", "", "310", "")});
      const conCuota = c.comparar({...base, modo: "cuota", cuota: "691,97", seguros: []});
      const imposible = c.comparar({...base, modo: "cuota", cuota: "300", seguros: []});
      const mensual = c.comparar({...base, periodo: "mes", seguros: [{nombre: "Vida", banco: "50", bonif: "0,2", nuestro: "22"},
                                                                     {nombre: "Hogar", banco: "26", bonif: "0,1", nuestro: ""}]});
      const nombres = (r) => r.esc.S.map(f => f.nombre);
      console.log(JSON.stringify({quedarse, parcial, todo, umbral, conCuota, imposible, mensual,
        S: [nombres(quedarse), nombres(parcial), nombres(todo)],
        textos: [c.textos(quedarse), c.textos(parcial), c.textos(mensual)], detalle: c.detalleSeguros(quedarse),
        detalleUmbral: c.detalleSeguros(umbral), wa: c.mensajeWhatsApp(parcial, "https://tecubrimos.com/x"),
        form: c.resumenFormulario(parcial)}));
    """)
    q = r["quedarse"]
    # 150.000 € a 25 años al 2,75 %: 691,97 € al mes (la misma cuota que el ejemplo de la web).
    assert round(q["cuotaCon"], 2) == 691.97 and q["estado"] == "resultado"
    # Al cambiar vida (0,20) y hogar (0,10, escrito «10»), el tipo sube al 3,05 %.
    assert round(q["todo"]["tipoSin"], 2) == 3.05 and round(q["todo"]["bonifMes"], 2) == 23.26
    assert q["veredicto"] == "banco" and r["S"][0] == ["Vida", "Hogar"] and round(q["balanceMes"], 2) == -2.42
    vida, hogar = q["filas"]
    assert round(vida["valorAno"]) == 185 and round(vida["maxNuestroAno"]) == 235 and vida["estado"] == "banco"
    assert hogar["estado"] == "igual"
    assert r["parcial"]["veredicto"] == "cambiar" and r["parcial"]["parcial"] and r["S"][1] == ["Vida"]
    assert round(r["parcial"]["esc"]["tipoSin"], 2) == 2.95
    assert r["todo"]["veredicto"] == "cambiar" and not r["todo"]["parcial"] and r["S"][2] == ["Vida", "Hogar"]
    assert r["umbral"]["estado"] == "umbral" and round(r["umbral"]["bonifTotal"], 2) == 0.3
    assert [round(f["maxNuestroAno"]) for f in r["umbral"]["filas"]] == [235, 218]
    assert abs(r["conCuota"]["meses"] - 300) < 0.05
    assert r["imposible"]["estado"] == "vacio" and "no se acabaría de pagar" in r["imposible"]["errores"]["cuota"]
    assert r["mensual"]["veredicto"] == "cambiar" and r["mensual"]["pendientes"][0]["nombre"] == "Hogar"
    t_quedarse, t_parcial, t_mensual = r["textos"]
    assert t_quedarse["titulo"] == "Hoy te compensa seguir con el banco"
    assert t_parcial["parcial"] == "Cambia a Te Cubrimos: Vida. Mantén en el banco: Hogar."
    assert t_mensual["titulo"] == "Te sale a cuenta cambiarte"
    assert [d["etiqueta"] for d in r["detalle"]] == ["Mejor en el banco", "Casi igual"]
    assert "por menos de 235\u00a0€ al año" in r["detalle"][0]["texto"]
    assert [d["etiqueta"] for d in r["detalleUmbral"]] == ["Precio para cambiar", "Precio para cambiar"]
    assert "bonifica 0,20 %" in r["wa"] and "me compensa cambiar Vida y dejar Hogar en el banco" in r["wa"]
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
        page.fill("#c-tipo", "2,75")
        page.click("h1")
        assert page.input_value("#c-capital") == "150.000"
        assert page.inner_text('[data-salida="cifra"]') == "691,97\u00a0€ al mes"
        filas = page.locator(".calc-producto")
        filas.nth(0).locator('[name="p_banco"]').fill("600")
        filas.nth(0).locator('[name="p_bonif"]').fill("20")
        filas.nth(1).locator('[name="p_banco"]').fill("310")
        filas.nth(1).locator('[name="p_bonif"]').fill("0,10")
        page.click("h1")
        assert filas.nth(0).locator('[name="p_bonif"]').input_value() == "0,20"
        assert page.inner_text('[data-salida="titulo"]').lower() == "tus bonificaciones valen"
        filas.nth(0).locator('[name="p_nuestro"]').fill("260")
        filas.nth(1).locator('[name="p_nuestro"]').fill("290")
        assert page.inner_text('[data-salida="cifra"]') == "Ahorras 13\u00a0€ al mes"
        assert page.inner_text('[data-salida="parcial"]') == "Cambia a Te Cubrimos: Seguro de vida. Mantén en el banco: Seguro de hogar."
        assert page.locator(".calc-detalle li").count() == 2
        assert "wa.me/34971881159?text=" in page.get_attribute('[data-accion="whatsapp"]', "href")
        page.click('[data-accion="llamar"]')
        assert page.input_value("#f-comentario").startswith("Calculadora de la hipoteca: capital pendiente 150.000 €")
        page.goto((out / SLUG / "index.html").as_uri() + "?capital=150000&meses=300&tipo=2.75&seguro=Vida~420~0.2~260&seguro=Hogar~310~0.1~220")
        assert page.locator(".calc-producto").count() == 2
        assert page.inner_text('[data-salida="cifra"]') == "Cambiarlo todo te costaría 2,42\u00a0€ al mes"
        browser.close()
    assert errores == []
