import pytest

from tecubrimos.instagram import InstagramClient, InstagramError, refresh_instagram_token


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.text = str(data)

    def json(self):
        return self._data


class FakeGraph:
    """Simula la Graph API de Instagram y registra las llamadas."""

    def __init__(self, fail_first_with=None):
        self.calls = []
        self.n = 0
        self.fail_first_with = fail_first_with

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, dict(data)))
        if self.fail_first_with is not None:
            code, self.fail_first_with = self.fail_first_with, None
            return Resp(500, {"error": {"message": "temporal", "code": code}})
        self.n += 1
        if url.endswith("/media_publish"):
            return Resp(200, {"id": f"MEDIA{self.n}"})
        return Resp(200, {"id": f"C{self.n}"})

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, dict(params)))
        if params.get("fields") == "status_code,status":
            return Resp(200, {"status_code": "FINISHED"})
        if params.get("fields") == "permalink":
            return Resp(200, {"permalink": "https://www.instagram.com/p/abc/"})
        return Resp(200, {})


def client(graph):
    return InstagramClient("1784", "TOKEN", session=graph, sleep=lambda s: None)


def test_publish_carousel_flow():
    g = FakeGraph()
    res = client(g).publish_carousel(["https://x/1.jpg", "https://x/2.jpg"], "Hola")
    posts = [c for c in g.calls if c[0] == "POST"]
    assert posts[0][2]["is_carousel_item"] == "true" and posts[0][2]["image_url"] == "https://x/1.jpg"
    assert posts[2][2]["media_type"] == "CAROUSEL" and posts[2][2]["children"] == "C1,C2"
    assert posts[3][1].endswith("/1784/media_publish")
    assert res.permalink == "https://www.instagram.com/p/abc/"
    assert all(c[2]["access_token"] == "TOKEN" for c in g.calls)
    assert g.calls[0][1].startswith("https://graph.instagram.com/v25.0/")


def test_publish_reel_flow():
    g = FakeGraph()
    client(g).publish_reel("https://x/reel.mp4", "Texto", cover_url="https://x/cover.jpg")
    first = g.calls[0][2]
    assert first["media_type"] == "REELS" and first["video_url"].endswith(".mp4") and first["share_to_feed"] == "true"


def test_transient_error_is_retried():
    g = FakeGraph(fail_first_with=2)
    res = client(g).publish_image("https://x/1.jpg", "Hola")
    assert res.media_id.startswith("MEDIA")


def test_expired_token_gives_clear_message():
    class Bad(FakeGraph):
        def post(self, url, data=None, timeout=None):
            return Resp(400, {"error": {"message": "Error validating access token", "code": 190}})

    with pytest.raises(InstagramError) as exc:
        client(Bad()).publish_image("https://x/1.jpg", "Hola")
    assert "token" in str(exc.value).lower() and exc.value.code == 190


def test_refresh_token():
    class S:
        def get(self, url, params=None, timeout=None):
            assert params["grant_type"] == "ig_refresh_token"
            return Resp(200, {"access_token": "NEW", "token_type": "bearer", "expires_in": 5183944})

    assert refresh_instagram_token("OLD", session=S())["access_token"] == "NEW"


class UnifiedGraph:
    """Simula graph.facebook.com con un token de usuario del sistema (Unified Login)."""

    def __init__(self, accounts):
        self.accounts = accounts  # {id: username}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, dict(params)))
        if url.endswith("/me/assigned_instagram_accounts"):
            return Resp(200, {"data": [{"id": i} for i in self.accounts]})
        for ig_id, user in self.accounts.items():
            if url.endswith(f"/{ig_id}"):
                return Resp(200, {"id": ig_id, "username": user})
        return Resp(400, {"error": {"message": "Unsupported get request", "code": 100}})

    def post(self, url, data=None, timeout=None):
        raise AssertionError("no debería publicar")


def test_host_segun_el_token():
    from tecubrimos.instagram import host_for_token, is_system_token
    assert host_for_token("EAAGabc") == "graph.facebook.com"
    assert host_for_token("IGAAabc", "graph.facebook.com") == "graph.instagram.com"
    assert host_for_token("otro", "graph.instagram.com") == "graph.instagram.com"
    assert is_system_token(" EAAG123 ") and not is_system_token("IGAA123")


def test_unified_login_encuentra_la_cuenta_de_la_marca():
    g = UnifiedGraph({"17841400000000001": "otra_cuenta", "17841400000000002": "tecubrimosseguros"})
    c = InstagramClient("", "EAAGTOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    assert c.resolve_facebook_account("@TecubrimosSeguros") == "17841400000000002"
    assert g.calls[0][1] == "https://graph.facebook.com/v25.0/me/assigned_instagram_accounts"


def test_unified_login_una_sola_cuenta_y_ninguna():
    g = UnifiedGraph({"17841400000000009": None})
    c = InstagramClient("", "EAAGTOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    assert c.resolve_facebook_account("tecubrimosseguros") == "17841400000000009"
    vacio = InstagramClient("", "EAAGTOKEN", host="graph.facebook.com", session=UnifiedGraph({}), sleep=lambda s: None)
    with pytest.raises(InstagramError):
        vacio.resolve_facebook_account("tecubrimosseguros")


class MusicGraph(FakeGraph):
    """Graph API con búsqueda de música; puede rechazar el contenedor que lleva música."""

    def __init__(self, tracks=None, audio_falla=False):
        super().__init__()
        self.tracks = tracks if tracks is not None else [
            {"audio_id": "A1", "title": "Sunrise", "display_artist": "Meta Sound"},
            {"audio_id": "A2", "title": "Morning", "display_artist": "Meta Sound"}]
        self.audio_falla = audio_falla

    def get(self, url, params=None, timeout=None):
        if url.endswith("/ig_audio"):
            self.calls.append(("GET", url, dict(params)))
            return Resp(200, {"audio": self.tracks})
        return super().get(url, params, timeout)

    def post(self, url, data=None, timeout=None):
        if self.audio_falla and "audio_configuration" in (data or {}):
            self.calls.append(("POST", url, dict(data)))
            return Resp(400, {"error": {"message": "audio no disponible", "code": 100}})
        return super().post(url, data, timeout)


def test_reel_con_musica_y_vuelta_atras_sin_musica():
    import json

    g = MusicGraph()
    c = InstagramClient("1784", "EAATOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    assert [t["audio_id"] for t in c.search_audio("uplifting")] == ["A1", "A2"]
    busqueda = [x for x in g.calls if x[1].endswith("/ig_audio")][0][2]
    assert busqueda["audio_type"] == "music" and busqueda["user_id"] == "1784" and busqueda["search_query"] == "uplifting"
    c.publish_reel("https://x/reel.mp4", "Hola", "https://x/cover.jpg", audio_id="A1")
    reel = [x for x in g.calls if x[0] == "POST" and x[2].get("media_type") == "REELS"][0][2]
    assert json.loads(reel["audio_configuration"]) == {"audio_id": "A1", "audio_volume": 100, "video_volume": 0}

    # si Instagram rechaza la música, el reel se publica igual, sin ella
    g = MusicGraph(audio_falla=True)
    c = InstagramClient("1784", "EAATOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    res = c.publish_reel("https://x/reel.mp4", "Hola", None, audio_id="A1")
    reels = [x for x in g.calls if x[0] == "POST" and x[2].get("media_type") == "REELS"]
    assert len(reels) == 2 and "audio_configuration" not in reels[1][2]
    assert res.media_id.startswith("MEDIA") and c.warnings



def test_eleccion_de_musica_por_producto(settings):
    import copy

    from tecubrimos.content import load_posts
    from tecubrimos.publisher import music_ok, pick_music

    posts = {p.id: p for p in load_posts(settings.content_file)}
    fijas = settings.brand["instagram"]["musica_reels"]["fijas"]
    # con canciones fijas no hace falta buscar
    g = MusicGraph()
    c = InstagramClient("1784", "EAATOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    audio_id, _ = pick_music(c, posts["reel-entierro-precio"], settings.brand)
    assert audio_id in fijas["decesos"] and not g.calls

    # sin canciones fijas: busca y descarta las que no encajan con la marca
    brand = copy.deepcopy(settings.brand)
    brand["instagram"]["musica_reels"]["fijas"] = {}
    g = MusicGraph(tracks=[{"audio_id": "X", "title": "Happy Birthday Piano"},
                           {"audio_id": "A1", "title": "Sunrise", "display_artist": "Meta Sound"}])
    c = InstagramClient("1784", "EAATOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    audio_id, nombre = pick_music(c, posts["reel-mitos-dinero"], brand)
    assert audio_id == "A1" and "Meta Sound" in nombre
    assert not music_ok({"title": "Holiday Bells"}) and music_ok({"title": "Peaceful Piano"})
    # decesos: si la búsqueda no da nada, no se usa la música en tendencia
    g = MusicGraph(tracks=[])
    c = InstagramClient("1784", "EAATOKEN", host="graph.facebook.com", session=g, sleep=lambda s: None)
    assert pick_music(c, posts["reel-entierro-precio"], brand) == (None, None)
    # con token de Instagram Login no hay API de audio: sin música y sin llamadas
    g = MusicGraph()
    c = InstagramClient("1784", "IGTOKEN", session=g, sleep=lambda s: None)
    assert pick_music(c, posts["reel-mitos-dinero"], settings.brand) == (None, None) and not g.calls
