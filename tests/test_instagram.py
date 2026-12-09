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
