"""Comenta PRECIO → enlace por mensaje (en las publicaciones de Instagram los enlaces no se pueden tocar)."""
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from tecubrimos.captions import build_caption
from tecubrimos.comentarios import EstadoComentarios, estado_path, mensaje_para, operativos, pide_enlace, responder
from tecubrimos.config import load_yaml
from tecubrimos.content import load_posts, post_from_dict
from tecubrimos.instagram import InstagramError
from tecubrimos.links import enlace_directo
from tecubrimos.state import State

MAD = ZoneInfo("Europe/Madrid")
AHORA = datetime(2026, 12, 23, 10, 0, tzinfo=MAD)


def _post(settings, pid):
    return next(p for p in load_posts(settings.content_file) if p.id == pid)


class FakeIG:
    ig_user_id = "1784"

    def __init__(self, comentarios=None, permisos=("instagram_basic", "instagram_manage_comments",
                                                    "instagram_manage_messages"), error_envio=None):
        self.comentarios = comentarios or {}
        self.permisos = permisos
        self.error_envio = error_envio
        self.mensajes, self.respuestas, self.leidos = [], [], []

    def permissions(self):
        return None if self.permisos is None else list(self.permisos)

    def comments(self, media_id):
        self.leidos.append(media_id)
        return self.comentarios.get(media_id, [])

    def private_reply(self, comment_id, text):
        if self.error_envio:
            raise self.error_envio
        self.mensajes.append((comment_id, text))
        return {"recipient_id": "U1", "message_id": "MSG"}

    def reply_comment(self, comment_id, message):
        self.respuestas.append((comment_id, message))
        return "R1"


def _publicado(settings, post_id, media_id, cuando=AHORA - timedelta(hours=20), formato="reel"):
    st = State.load(settings.state_file)
    st.record(post_id, cuando.strftime("%Y-%m-%dT%H:%M"), media_id, None, formato, cuando)
    st.save()


def _c(cid, texto, usuario="lucia", autor="U9", hace=timedelta(hours=2)):
    return {"id": cid, "text": texto, "username": usuario, "from": {"id": autor, "username": usuario},
            "timestamp": (AHORA - hace).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S+0000")}


# ── Palabras y enlaces ──────────────────────────────────────────────────
@pytest.mark.parametrize("texto,pide", [
    ("PRECIO", True), ("Precio!!", True), ("precio por favor 🙏", True), ("Me interesa, info", True),
    ("¿Me pasas el enlace?", True), ("PRÉCIO", True), ("Aprecio mucho vuestro trabajo", False),
    ("Qué bonito", False), ("", False)])
def test_palabras_clave(settings, texto, pide):
    assert pide_enlace(texto, settings.brand["comentarios"]["palabras"]) is pide


def test_enlace_directo_de_cada_publicacion(settings):
    brand = settings.brand
    salud = urlsplit(enlace_directo(_post(settings, "reel-salud-espera"), brand))
    assert (salud.netloc, salud.path) == ("servibroker.es", "/seguro-de-salud/")
    q = parse_qs(salud.query)
    assert q["utm_medium"] == ["mensaje"] and q["utm_content"] == ["reel-salud-espera"]
    assert enlace_directo(_post(settings, "reel-baja-autonomo"), brand) == \
        "https://tecubrimos.com/seguro-de-baja-laboral/?desde=mensaje-reel-baja-autonomo#precio"
    assert enlace_directo(_post(settings, "reel-te-cubrimos"), brand) == \
        "https://tecubrimos.com/presupuesto/?desde=mensaje-reel-te-cubrimos#precio"
    # Los reels de la calculadora llevan a la calculadora; las imágenes, al tarificador de su producto
    assert enlace_directo(_post(settings, "viral-hipoteca-para"), brand).startswith(
        "https://tecubrimos.com/calculadora-bonificacion-hipoteca/?desde=mensaje-viral-hipoteca-para")
    imagen = next(p for p in load_posts(settings.content_file) if p.formato == "imagen" and p.producto == "decesos")
    assert "/seguro-de-decesos/" in enlace_directo(imagen, brand)


def test_texto_del_mensaje(settings):
    texto = mensaje_para(_post(settings, "reel-baja-autonomo"), settings.brand)
    assert "pedir tu precio del seguro de baja laboral" in texto
    assert "https://tecubrimos.com/seguro-de-baja-laboral/?desde=mensaje-reel-baja-autonomo#precio" in texto
    assert "Servibroker Perelló" in texto and "{" not in texto


def test_la_invitacion_solo_sale_si_funciona(settings):
    post = _post(settings, "reel-salud-espera")
    hashtags = load_yaml(settings.hashtags_file)
    llamada = settings.brand["comentarios"]["llamada"]
    assert llamada not in build_caption(post, settings.brand, hashtags)
    con = build_caption(post, settings.brand, hashtags, comentarios=True)
    assert con.index(llamada) < con.index("enlace en la bio")
    assert not operativos(settings)   # sin comprobar todavía
    est = EstadoComentarios(estado_path(settings), permisos=True, lectura=True)
    est.save(AHORA)
    assert operativos(settings)
    settings.brand["comentarios"]["activa"] = False
    assert not operativos(settings)


# ── Contestar ───────────────────────────────────────────────────────────
def test_manda_el_enlace_a_quien_comenta_precio(settings):
    _publicado(settings, "reel-baja-autonomo", "M1")
    ig = FakeIG({"M1": [_c("C1", "PRECIO"), _c("C2", "Qué buen consejo", "pepe"),
                        _c("C3", "precio", "tecubrimosseguros", autor="1784")]})
    lineas = responder(settings, AHORA, client=ig)
    assert [m[0] for m in ig.mensajes] == ["C1"]
    assert "seguro-de-baja-laboral/?desde=mensaje-reel-baja-autonomo#precio" in ig.mensajes[0][1]
    assert ig.respuestas == [("C1", settings.brand["comentarios"]["respuesta_publica"])]
    assert any("@lucia" in line for line in lineas) and any("está listo" in line for line in lineas)
    est = EstadoComentarios.load(estado_path(settings))
    assert est.operativo and est.envio == "ok"
    assert {k: v["resultado"] for k, v in est.atendidos.items()} == {
        "C1": "enlace enviado", "C2": "sin palabra clave", "C3": "propio"}
    # La siguiente revisión no repite nada
    responder(settings, AHORA + timedelta(minutes=15), client=ig)
    assert len(ig.mensajes) == 1 and len(ig.respuestas) == 1


def test_solo_publicaciones_de_los_ultimos_dias(settings):
    _publicado(settings, "reel-te-cubrimos", "VIEJO", cuando=AHORA - timedelta(days=9))
    _publicado(settings, "reel-salud-espera", "NUEVO")
    ig = FakeIG({"VIEJO": [_c("C1", "precio")], "NUEVO": [_c("C2", "precio", hace=timedelta(days=8))]})
    responder(settings, AHORA, client=ig)
    assert ig.leidos == ["NUEVO"] and ig.mensajes == []
    assert EstadoComentarios.load(estado_path(settings)).atendidos["C2"]["resultado"] == "fuera de plazo"


def test_sin_publicaciones_recientes_no_llama_a_instagram(settings):
    assert responder(settings, AHORA, client=None) == []   # sin cliente: no hace falta ni crearlo


def test_faltan_permisos(settings):
    _publicado(settings, "reel-salud-espera", "M1")
    ig = FakeIG({"M1": [_c("C1", "precio")]}, permisos=("instagram_basic", "instagram_content_publish"))
    lineas = responder(settings, AHORA, client=ig)
    assert ig.leidos == [] and ig.mensajes == []
    assert "instagram_manage_comments, instagram_manage_messages" in lineas[0]
    assert not EstadoComentarios.load(estado_path(settings)).operativo


def test_si_instagram_no_deja_mandar_mensajes(settings):
    _publicado(settings, "reel-salud-espera", "M1")
    error = InstagramError("Instagram respondió 400: (#10) Application does not have permission", code=10)
    ig = FakeIG({"M1": [_c("C1", "precio")]}, error_envio=error)
    responder(settings, AHORA, client=ig)
    est = EstadoComentarios.load(estado_path(settings))
    assert not est.operativo and est.envio.startswith("bloqueado") and "C1" not in est.atendidos
    # Cuando Instagram ya deja (permisos, app publicada), sale el que estaba pendiente y vuelve a funcionar
    ig.error_envio = None
    responder(settings, AHORA + timedelta(minutes=15), client=ig)
    assert [m[0] for m in ig.mensajes] == ["C1"] and EstadoComentarios.load(estado_path(settings)).operativo


def test_un_fallo_puntual_se_reintenta_tres_veces(settings):
    _publicado(settings, "reel-salud-espera", "M1")
    ig = FakeIG({"M1": [_c("C1", "precio")]},
                error_envio=InstagramError("Instagram respondió 400: el usuario no está disponible", code=551))
    for i in range(4):
        responder(settings, AHORA + timedelta(minutes=15 * i), client=ig)
    est = EstadoComentarios.load(estado_path(settings))
    assert est.atendidos["C1"]["resultado"].startswith("error") and est.fallos == {}


def test_el_registro_se_guarda_ordenado(settings):
    _publicado(settings, "reel-salud-espera", "M1")
    responder(settings, AHORA, client=FakeIG({"M1": [_c("C1", "precio")]}))
    data = json.loads(estado_path(settings).read_text(encoding="utf-8"))
    assert data["operativo"] is True and data["atendidos"]["C1"]["post_id"] == "reel-salud-espera"


def test_publicar_lleva_la_invitacion_cuando_funciona(settings):
    from tecubrimos.publisher import publish_now
    from tests.test_historias import FakeClient, OkHead

    out = publish_now(settings, "reel-te-cubrimos", dry_run=True)
    assert settings.brand["comentarios"]["llamada"] not in out.message
    EstadoComentarios(estado_path(settings), permisos=True, lectura=True).save(AHORA)
    fc = FakeClient()
    capt = []
    fc.publish_reel = lambda url, caption, cover=None, audio_id=None: (capt.append(caption), FakeClient.publish_reel(fc, url, caption))[1]
    publish_now(settings, "reel-te-cubrimos", client=fc, http=OkHead())
    assert settings.brand["comentarios"]["llamada"] in capt[0]


def test_validar_publicacion_con_enlace_raro(settings):
    raro = post_from_dict({**_post(settings, "reel-te-cubrimos").raw, "historia": {"enlace": "nada"}})
    assert enlace_directo(raro, settings.brand) is None
    assert settings.brand["marca"]["web"] in mensaje_para(raro, settings.brand)
