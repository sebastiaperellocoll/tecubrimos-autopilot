"""Historias: cada reel se sube también a historias con el enlace corto de su producto escrito.

La API de Instagram no deja poner la pegatina de enlace, así que el enlace va escrito
(tecubrimos.com/salud…) y esas direcciones cortas llevan al tarificador de cada producto.
"""
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from tecubrimos.content import load_posts, post_from_dict, validate_posts
from tecubrimos.instagram import InstagramClient, InstagramError, PublishResult
from tecubrimos.links import short_links, story_link
from tecubrimos.publisher import pending_stories, publish_due, publish_now, story_url
from tecubrimos.state import State

MAD = ZoneInfo("Europe/Madrid")
SABADO_REEL = datetime(2026, 12, 19, 11, 7, tzinfo=MAD)      # franja de reel (sábado 11:00)
LUNES_ESTATICA = datetime(2026, 12, 14, 13, 37, tzinfo=MAD)  # franja de imagen/carrusel


class OkHead:
    def __init__(self, missing=()):
        self.missing = tuple(missing)

    def head(self, url, timeout=None, allow_redirects=True):
        class R:
            status_code = 404 if url.endswith(self.missing) and self.missing else 200
        return R()


class FakeClient:
    def __init__(self, story_errors=0):
        self.published = []
        self.stories = []
        self.story_errors = story_errors

    def publish_carousel(self, urls, caption):
        self.published.append(("carrusel", urls))
        return PublishResult("M1", "https://www.instagram.com/p/1/", "C1")

    def publish_image(self, url, caption):
        self.published.append(("imagen", [url]))
        return PublishResult("M2", "https://www.instagram.com/p/2/", "C2")

    def publish_reel(self, url, caption, cover=None, audio_id=None):
        self.published.append(("reel", [url]))
        return PublishResult("M3", "https://www.instagram.com/reel/3/", "C3")

    def publish_story_video(self, url):
        if self.story_errors:
            self.story_errors -= 1
            raise InstagramError("Instagram respondió 500: temporal", code=2)
        self.stories.append(url)
        return PublishResult(f"S{len(self.stories)}", None, "CS")


def _post(settings, pid):
    return next(p for p in load_posts(settings.content_file) if p.id == pid)


# ── Enlaces ──────────────────────────────────────────────────────────────
def test_cada_producto_lleva_a_su_tarificador(settings):
    for pid, producto in (("reel-salud-espera", "salud"), ("reel-3-errores-vida", "vida"),
                          ("reel-decesos-abuelos", "decesos")):
        info = story_link(_post(settings, pid), settings.brand)
        assert info["texto"] == f"tecubrimos.com/{producto}"
        destino = urlsplit(info["destino"])
        assert destino.netloc == "servibroker.es" and destino.path == f"/seguro-de-{producto}/"
        q = parse_qs(destino.query)
        assert q["utm_medium"] == ["historia"] and q["utm_campaign"] == [f"tecubrimos_{producto}"]
        assert f"«{producto.upper()}»" in info["pista"]


def test_baja_laboral_lleva_a_su_formulario(settings, tmp_path):
    from tecubrimos.build import build_site

    info = story_link(_post(settings, "reel-baja-autonomo"), settings.brand)
    assert info["texto"] == "tecubrimos.com/baja" and "«BAJA»" in info["pista"]
    assert info["destino"] == "/seguro-de-baja-laboral/?desde=historia#precio"
    build_site(settings, tmp_path / "dist")
    assert 'url=/seguro-de-baja-laboral/?desde=historia#precio"' in (
        tmp_path / "dist" / "baja" / "index.html").read_text(encoding="utf-8")


def test_marca_y_calculadora(settings):
    marca = story_link(_post(settings, "reel-te-cubrimos"), settings.brand)
    assert marca["texto"] == "tecubrimos.com/precio" and marca["destino"] == "/presupuesto/?desde=historia#precio"
    # Los reels que anuncian la calculadora llevan a la calculadora («historia: {enlace: hipoteca}»)
    calc = story_link(_post(settings, "viral-hipoteca-para"), settings.brand)
    assert calc["texto"] == "tecubrimos.com/hipoteca"
    assert calc["destino"].startswith("/calculadora-bonificacion-hipoteca/")


def test_que_piezas_van_a_historias(settings):
    posts = load_posts(settings.content_file)
    reels = [p for p in posts if p.formato == "reel"]
    assert reels and all(story_link(p, settings.brand) for p in reels)
    assert all(story_link(p, settings.brand) is None for p in posts if p.formato in ("imagen", "carrusel"))
    sin = post_from_dict({**_post(settings, "reel-te-cubrimos").raw, "historia": False})
    assert story_link(sin, settings.brand) is None
    settings.brand["historias"]["activa"] = False
    assert story_link(reels[0], settings.brand) is None


def test_enlace_que_no_existe(settings):
    mal = post_from_dict({**_post(settings, "reel-te-cubrimos").raw, "historia": {"enlace": "nada"}})
    with pytest.raises(ValueError, match="nada"):
        story_link(mal, settings.brand)


def test_validacion_del_campo_historia(settings):
    hashtags = __import__("tecubrimos.config", fromlist=["load_yaml"]).load_yaml(settings.hashtags_file)
    base = _post(settings, "reel-te-cubrimos").raw
    for valor, ok in ((False, True), ({"enlace": "vida"}, True), ({"enlace": ""}, False),
                      ({"link": "vida"}, False), ("vida", False), (True, False)):
        errores = validate_posts([post_from_dict({**base, "historia": valor})], hashtags)
        assert (not errores) == ok, (valor, errores)
    imagen = next(p for p in load_posts(settings.content_file) if p.formato == "imagen").raw
    assert validate_posts([post_from_dict({**imagen, "historia": {"enlace": "vida"}})], hashtags)


def test_configuracion_de_enlaces_cortos(settings):
    from tecubrimos.build import enlaces_cortos_web

    brand = settings.brand
    with pytest.raises(ValueError, match="presupuesto"):
        enlaces_cortos_web(brand, {"calculadora-bonificacion-hipoteca"})          # «/presupuesto/» no existe
    with pytest.raises(ValueError, match="ya hay una página"):
        enlaces_cortos_web(brand, {"salud", "presupuesto", "calculadora-bonificacion-hipoteca"})
    for malo in ({"Salud": "portal:salud"}, {"x1": "portal:coches"}, {"x1": "/presupuesto/"},
                 {"x1": "https://otra.web/"}, {"x1": "../fuera"}):
        with pytest.raises(ValueError):
            short_links({**brand, "enlaces_cortos": malo})


def test_la_web_publica_los_enlaces_cortos(settings, tmp_path):
    from tecubrimos.build import build_site

    out = tmp_path / "dist"
    build_site(settings, out)
    salud = (out / "salud" / "index.html").read_text(encoding="utf-8")
    assert 'http-equiv="refresh"' in salud and "noindex" in salud
    assert "https://servibroker.es/seguro-de-salud/?utm_source=instagram&amp;utm_medium=historia" in salud
    precio = (out / "precio" / "index.html").read_text(encoding="utf-8")
    assert 'url=/presupuesto/?desde=historia#precio"' in precio
    assert (out / "hipoteca" / "index.html").exists() and (out / "decesos" / "index.html").exists()
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "/salud/" not in sitemap and "/precio/" not in sitemap


# ── Publicación ──────────────────────────────────────────────────────────
def test_el_reel_sale_y_despues_su_historia(settings):
    fc = FakeClient()
    out = publish_due(settings, SABADO_REEL, client=fc, http=OkHead())
    assert out.status == "published" and fc.published[0][0] == "reel"
    post = _post(settings, out.post_id)
    assert fc.stories == [story_url(post, "https://media.example.org")]
    assert fc.stories[0] == f"https://media.example.org/media/{post.id}/historia.mp4"
    texto = story_link(post, settings.brand)["texto"]
    assert f"Historia con el enlace {texto} subida" in out.message
    rec = State.load(settings.state_file).last_record(post.id)
    assert rec["historia"]["media_id"] == "S1" and rec["historia"]["enlace"] == texto


def test_las_piezas_estaticas_no_van_a_historias(settings):
    fc = FakeClient()
    out = publish_due(settings, LUNES_ESTATICA, client=fc, http=OkHead())
    assert out.status == "published" and fc.published[0][0] == "carrusel"
    assert fc.stories == [] and "Historia" not in out.message


def test_si_falla_la_historia_el_reel_queda_y_se_reintenta(settings):
    fc = FakeClient(story_errors=1)
    out = publish_due(settings, SABADO_REEL, client=fc, http=OkHead())
    assert out.status == "published" and "se reintenta" in out.message
    st = State.load(settings.state_file)
    assert st.is_published(out.post_id) and not st.story_done(out.post_id)
    assert st.recent_failures(State.story_key(out.post_id)) == 1
    assert st.recent_failures(out.post_id) == 0     # el reel no cuenta como fallido
    # Media hora después no hay franja abierta, pero la historia pendiente se reintenta
    again = publish_due(settings, SABADO_REEL + timedelta(minutes=30), client=fc, http=OkHead())
    assert again.status == "idle" and "Historia con el enlace" in again.message
    assert len(fc.published) == 1 and len(fc.stories) == 1
    assert State.load(settings.state_file).story_done(out.post_id)
    # Y ya no se vuelve a subir
    third = publish_due(settings, SABADO_REEL + timedelta(minutes=60), client=fc, http=OkHead())
    assert len(fc.stories) == 1 and "Historia" not in third.message


def test_sin_video_de_historia_se_apunta_el_fallo(settings):
    fc = FakeClient()
    out = publish_due(settings, SABADO_REEL, client=fc, http=OkHead(missing=["historia.mp4"]))
    assert out.status == "published" and fc.stories == []
    assert "no está el vídeo de la historia" in out.message


def test_se_deja_de_reintentar(settings):
    fc = FakeClient(story_errors=10)
    out = publish_due(settings, SABADO_REEL, client=fc, http=OkHead())
    for minutos in (30, 60, 90, 120):
        last = publish_due(settings, SABADO_REEL + timedelta(minutes=minutos), client=fc, http=OkHead())
    st = State.load(settings.state_file)
    assert st.recent_failures(State.story_key(out.post_id)) == 3
    assert fc.story_errors == 10 - 3 and "Historia" not in last.message
    assert pending_stories(settings, st, load_posts(settings.content_file), SABADO_REEL + timedelta(hours=1)) == []


def test_pasadas_unas_horas_ya_no_se_sube(settings):
    fc = FakeClient(story_errors=1)
    out = publish_due(settings, SABADO_REEL, client=fc, http=OkHead())
    late = publish_due(settings, SABADO_REEL + timedelta(hours=7), client=fc, http=OkHead())
    assert fc.stories == [] and "Historia" not in late.message
    assert not State.load(settings.state_file).story_done(out.post_id)


def test_publicar_a_mano_tambien_sube_la_historia(settings):
    fc = FakeClient()
    out = publish_now(settings, "reel-te-cubrimos", client=fc, http=OkHead())
    assert out.status == "published" and fc.stories[0].endswith("/media/reel-te-cubrimos/historia.mp4")
    assert "tecubrimos.com/precio" in out.message


def test_la_simulacion_avisa_de_la_historia(settings):
    out = publish_now(settings, "reel-te-cubrimos", dry_run=True)
    assert out.status == "dry-run" and "historias con el enlace tecubrimos.com/precio" in out.message
    assert not settings.state_file.exists()


def test_api_de_historia_en_video():
    from tests.test_instagram import FakeGraph

    g = FakeGraph()
    res = InstagramClient("1784", "TOKEN", session=g, sleep=lambda s: None).publish_story_video("https://x/historia.mp4")
    first = g.calls[0][2]
    assert first["media_type"] == "STORIES" and first["video_url"] == "https://x/historia.mp4"
    assert "caption" not in first and "share_to_feed" not in first
    assert g.calls[-1][1].endswith("/1784/media_publish") and res.media_id.startswith("MEDIA")
