"""Felicitaciones de las fiestas: una pieza por fiesta y año, ese día a su hora, y ese día nada más."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tecubrimos import felicitaciones as fel
from tecubrimos.captions import build_caption
from tecubrimos.config import load_yaml
from tecubrimos.content import load_posts, validate_posts
from tecubrimos.instagram import PublishResult
from tecubrimos.links import story_link
from tecubrimos.publisher import music_ok, publish_due, wait_for_slot
from tecubrimos.scheduler import fixed_slots, open_slots, project_calendar, slots_for_day
from tecubrimos.state import State

MAD = ZoneInfo("Europe/Madrid")
HOY = date(2026, 12, 25)


class OkHead:
    def head(self, url, timeout=None, allow_redirects=True):
        class R:
            status_code = 200
        return R()


class FakeClient:
    host = "graph.instagram.com"

    def __init__(self):
        self.published = []

    def publish_reel(self, url, caption, cover=None, audio_id=None):
        self.published.append(("reel", url, caption))
        return PublishResult("M9", "https://www.instagram.com/reel/9/", "C9")

    def publish_carousel(self, urls, caption):
        self.published.append(("carrusel", urls[0], caption))
        return PublishResult("M1", "https://www.instagram.com/p/1/", "C1")

    def publish_image(self, url, caption):
        self.published.append(("imagen", url, caption))
        return PublishResult("M2", "https://www.instagram.com/p/2/", "C2")

    def publish_story_video(self, url):
        self.published.append(("historia", url, None))
        return PublishResult("S9", None, "CS")


def _datos(settings):
    return fel.cargar(fel.archivo(settings.content_file))


def _todas(settings, hoy=HOY):
    return fel.todas(settings.content_file, hoy)


def test_fechas_de_las_fiestas():
    assert fel.pascua(2027) == date(2027, 3, 28) and fel.pascua(2028) == date(2028, 4, 16)
    assert fel.fecha_en({"pascua": -3}, 2027) == date(2027, 3, 25)            # Jueves Santo
    assert fel.fecha_en({"mes": 5, "domingo": 1}, 2027) == date(2027, 5, 2)   # Día de la Madre
    assert fel.fecha_en({"mes": 5, "domingo": 1}, 2028) == date(2028, 5, 7)
    assert fel.fecha_en({"mes": 5, "domingo": -1}, 2027) == date(2027, 5, 30)
    assert fel.fecha_en("12-25", 2027) == date(2027, 12, 25)
    for mala in ("25-12-2027", {"mes": 13, "domingo": 1}, {"mes": 5, "festivo": 1}, {"luna": 1}):
        with pytest.raises(ValueError):
            fel.fecha_en(mala, 2027)


def test_una_pieza_por_fiesta_y_año(settings):
    piezas = {p.id: p for p in fel.piezas(_datos(settings), date(2027, 1, 1), date(2027, 12, 31))}
    assert {"felicitacion-ano-nuevo-2027", "felicitacion-reyes-2027", "felicitacion-san-valentin-2027",
            "felicitacion-dia-del-padre-2027", "felicitacion-semana-santa-2027", "felicitacion-dia-de-la-madre-2027",
            "felicitacion-dia-de-los-abuelos-2027", "felicitacion-navidad-2027"} == set(piezas)
    ano = piezas["felicitacion-ano-nuevo-2027"]
    assert ano.fecha_fija == date(2027, 1, 1) and ano.hora_fija == "12:30" and ano.formato == "reel"
    assert "2027" in ano.slides[0].data["titulo"] and "{año}" not in ano.gancho + ano.cuerpo
    assert "#Feliz2027" in ano.raw["etiquetas"] and ano.slides[0].data["etiqueta"] == "1 de enero"
    assert piezas["felicitacion-dia-de-la-madre-2027"].slides[0].data["etiqueta"] == "2 de mayo"
    assert piezas["felicitacion-navidad-2027"].hora_fija == "11:00"
    # todas validan como cualquier pieza (plantillas, clips, textos) y caben en el texto de Instagram
    from tecubrimos.clips import load_clips
    assert validate_posts(list(piezas.values()), load_yaml(settings.hashtags_file), clips=load_clips(settings)) == []


def test_cambios_de_un_año_y_fiestas_apagadas():
    entry = {"clave": "prueba", "nombre": "Prueba", "fecha": "06-01", "hora": "12:00",
             "por_año": {2027: {"hora": "13:15"}, 2028: False},
             "diapositivas": [{"plantilla": "felicitacion", "titulo": "Hola {año}"}] * 2,
             "texto": {"gancho": "¡Hola {año}!"}}
    data = {"felicitaciones": [entry]}
    piezas = fel.piezas(data, date(2026, 1, 1), date(2028, 12, 31))
    assert [(p.id, p.hora_fija) for p in piezas] == [("felicitacion-prueba-2026", "12:00"),
                                                     ("felicitacion-prueba-2027", "13:15")]
    assert piezas[1].slides[0].data["titulo"] == "Hola 2027"
    assert fel.piezas({"felicitaciones": [dict(entry, activa=False)]}, date(2026, 1, 1), date(2028, 1, 1)) == []


def test_validar_felicitaciones():
    base = {"clave": "fiesta", "nombre": "Fiesta", "fecha": "06-01", "diapositivas": [], "texto": {}}
    assert fel.validar({"felicitaciones": [base]}, HOY) == []
    errores = fel.validar({"felicitaciones": [dict(base, hora="06:30"), dict(base, clave="Mal clave"),
                                              dict(base, clave="otra", fecha="31-31")]}, HOY)
    assert any("06:30" in e for e in errores) and any("clave" in e for e in errores)
    assert any("MM-DD" in e for e in errores)


def test_el_dia_de_la_fiesta_solo_sale_la_felicitacion(settings):
    posts = _todas(settings, date(2027, 1, 1))
    fijas = fixed_slots(posts, settings.schedule)
    # martes 5 de enero: había reel a las 20:30; ahora solo la felicitación de Reyes a las 12:00
    dia = slots_for_day(date(2027, 1, 5), settings.schedule, fijas)
    assert [(s.start.strftime("%H:%M"), s.post_id) for s in dia] == [("12:00", "felicitacion-reyes-2027")]
    # el resto de días, lo de siempre
    assert [s.start.strftime("%H:%M") for s in slots_for_day(date(2027, 1, 7), settings.schedule, fijas)] == ["20:30"]
    # en el calendario: la felicitación en su día y la cola sigue sin perder ninguna pieza
    cal = project_calendar(posts, set(), date(2027, 1, 1), settings.schedule, days=10)
    del_5 = [p.id for s, p in cal if s.start.date() == date(2027, 1, 5)]
    assert del_5 == ["felicitacion-reyes-2027"]
    assert cal[0][1].id == "felicitacion-ano-nuevo-2027"


def test_las_pausas_tambien_paran_la_felicitacion(settings):
    settings.schedule["pausas"] = ["2027-01-05"]
    fijas = fixed_slots(_todas(settings, date(2027, 1, 1)), settings.schedule)
    assert slots_for_day(date(2027, 1, 5), settings.schedule, fijas) == []


def test_publica_la_felicitacion_a_su_hora_con_su_historia(settings):
    fc = FakeClient()
    out = publish_due(settings, datetime(2026, 12, 25, 22, 16, tzinfo=MAD), client=fc, http=OkHead())
    assert out.status == "published" and out.post_id == "felicitacion-navidad-2026"
    kind, url, caption = fc.published[0]
    assert kind == "reel" and url.endswith("/media/felicitacion-navidad-2026/reel.mp4")
    assert fc.published[1][0] == "historia" and fc.published[1][1].endswith("/felicitacion-navidad-2026/historia.mp4")
    assert "sin enlace" in out.message
    rec = State.load(settings.state_file).last_record("felicitacion-navidad-2026")
    assert rec["slot"] == "2026-12-25T22:15 felicitacion-navidad-2026" and rec["historia"]["enlace"] is None
    # la siguiente ejecución no repite
    again = publish_due(settings, datetime(2026, 12, 25, 22, 40, tzinfo=MAD), client=fc, http=OkHead())
    assert again.status == "idle" and len(fc.published) == 2


def test_una_felicitacion_no_sale_al_dia_siguiente(settings):
    fijas = fixed_slots(_todas(settings), settings.schedule)
    assert [s.post_id for s in open_slots(datetime(2026, 12, 25, 23, 50, tzinfo=MAD), settings.schedule, fijas)] \
        == ["felicitacion-navidad-2026"]
    assert open_slots(datetime(2026, 12, 26, 0, 5, tzinfo=MAD), settings.schedule, fijas) == []


def test_ese_dia_no_sale_ninguna_otra_pieza(settings):
    fc = FakeClient()
    # 5 de enero a las 20:35, la hora del reel de los martes: no sale nada (la felicitación fue a las 12:00)
    st = State.load(settings.state_file)
    st.record("felicitacion-reyes-2027", "2027-01-05T12:00 felicitacion-reyes-2027", "M", None, "reel",
              datetime(2027, 1, 5, 12, 0, tzinfo=MAD))
    st.save()
    out = publish_due(settings, datetime(2027, 1, 5, 20, 35, tzinfo=MAD), client=fc, http=OkHead())
    assert out.status == "idle" and fc.published == []


def test_el_publicador_espera_a_la_hora_de_la_felicitacion(settings):
    res = wait_for_slot(settings, now=datetime(2026, 12, 25, 21, 40, tzinfo=MAD), max_minutes=140)
    assert res is not None
    seconds, slot = res
    assert slot.post_id == "felicitacion-navidad-2026" and round(seconds) == 35 * 60


def test_texto_de_la_felicitacion_sin_venta(settings):
    post = next(p for p in _todas(settings) if p.id == "felicitacion-navidad-2026")
    cap = build_caption(post, settings.brand, load_yaml(settings.hashtags_file), comentarios=True)
    assert cap.startswith("¡Feliz Navidad!")
    assert "enlace en la bio" not in cap and "Comenta PRECIO" not in cap
    assert "#FelizNavidad" in cap and "#tecubrimos" in cap and "IBS050MA" in cap
    assert story_link(post, settings.brand)["texto"] is None


def test_las_demas_piezas_siguen_igual(settings):
    """Las piezas de la cola no llevan fecha fija ni pierden su llamada a la acción."""
    hashtags = load_yaml(settings.hashtags_file)
    for p in load_posts(settings.content_file):
        assert p.fecha_fija is None
        assert "enlace en la bio" in build_caption(p, settings.brand, hashtags)


def test_musica_de_fiesta_solo_en_felicitaciones():
    navidad = {"title": "Christmas Morning", "display_artist": "Piano"}
    assert not music_ok(navidad) and music_ok(navidad, fiesta=True)
    assert not music_ok({"title": "Party (explicit)"}, fiesta=True)


def test_la_plantilla_de_felicitacion_no_rehace_las_demas_piezas(settings, tmp_path):
    """Cambiar la plantilla de felicitación no cambia la huella (ni obliga a regenerar) las otras piezas."""
    from tecubrimos.build import _digest

    otra = next(p for p in load_posts(settings.content_file) if p.formato == "imagen")
    navidad = next(p for p in _todas(settings) if p.id == "felicitacion-navidad-2026")
    antes = (_digest(otra, settings, {}), _digest(navidad, settings, {}))
    tpl = settings.templates_dir / "felicitacion.html.j2"
    tpl.write_text(tpl.read_text(encoding="utf-8") + "\n{# cambio #}\n", encoding="utf-8")
    assert _digest(otra, settings, {}) == antes[0]
    assert _digest(navidad, settings, {}) != antes[1]
