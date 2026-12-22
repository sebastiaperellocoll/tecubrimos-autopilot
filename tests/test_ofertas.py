"""Ofertas de la portada (content/ofertas.yaml): las mismas que anuncian los reels."""
from datetime import date

import pytest

from tecubrimos.build import build_site, ofertas_portada

PAGINAS = {"presupuesto", "calculadora-bonificacion-hipoteca", "seguro-de-salud", "seguro-de-baja-laboral"}


def _escribir(settings, texto):
    archivo = settings.root / "content" / "ofertas.yaml"
    archivo.write_text(texto, encoding="utf-8")


def test_las_ofertas_del_repositorio_son_validas(settings):
    activas = ofertas_portada(settings, date(2026, 12, 20), PAGINAS)
    assert [o["id"] for o in activas][:1] == ["promos-salud-fin-de-ano"]
    assert all(o["enlace"] and not o["enlace"].startswith("/") for o in activas)
    # La promoción de fin de año desaparece sola en enero.
    assert "promos-salud-fin-de-ano" not in [o["id"] for o in ofertas_portada(settings, date(2027, 1, 1), PAGINAS)]


def test_fechas_y_enlaces(settings):
    _escribir(settings, """ofertas:
  - {id: a, titulo: A, texto: t, boton: b, enlace: "presupuesto/#precio", desde: 2027-01-10}
  - {id: b, titulo: B, texto: t, boton: b, enlace: "calculadora-bonificacion-hipoteca/", hasta: 2027-01-05}
""")
    assert [o["id"] for o in ofertas_portada(settings, date(2027, 1, 1), PAGINAS)] == ["b"]
    assert [o["id"] for o in ofertas_portada(settings, date(2027, 1, 12), PAGINAS)] == ["a"]
    assert ofertas_portada(settings, date(2027, 1, 5), PAGINAS)[0]["hasta"] == "2027-01-05T23:59:59+01:00"
    _escribir(settings, """ofertas:
  - {id: c, titulo: C, texto: t, boton: b, enlace: "/pagina-que-no-existe/"}
""")
    with pytest.raises(ValueError, match="pagina-que-no-existe"):
        ofertas_portada(settings, date(2027, 1, 1), PAGINAS)


def test_la_portada_ensena_las_ofertas(settings, tmp_path):
    out = tmp_path / "dist"
    build_site(settings, out, today=date(2026, 12, 20))
    portada = (out / "index.html").read_text(encoding="utf-8")
    assert portada.count('class="oferta"') == 3
    assert 'href="presupuesto/?producto=salud&amp;desde=promo-salud-fin-de-ano#precio"' in portada
    assert 'data-hasta="2026-12-31T23:59:59+01:00"' in portada
    out2 = tmp_path / "dist2"
    build_site(settings, out2, today=date(2027, 1, 2))
    portada2 = (out2 / "index.html").read_text(encoding="utf-8")
    # En enero ya no está la promoción de salud y ha entrado la de la baja laboral (desde el 30/12), la primera.
    assert portada2.count('class="oferta"') == 3
    assert portada2.index('data-oferta="baja-laboral-autonomos"') < portada2.index('data-oferta="revision-gratis"')
