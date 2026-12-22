from datetime import datetime
from zoneinfo import ZoneInfo

from tecubrimos.instagram import PublishResult
from tecubrimos.publisher import publish_due, publish_now
from tecubrimos.state import State

MAD = ZoneInfo("Europe/Madrid")


class OkHead:
    def head(self, url, timeout=None, allow_redirects=True):
        class R:
            status_code = 200
        return R()


class FakeClient:
    def __init__(self):
        self.published = []

    def publish_carousel(self, urls, caption):
        self.published.append(("carrusel", urls, caption))
        return PublishResult("M1", "https://www.instagram.com/p/1/", "C1")

    def publish_image(self, url, caption):
        self.published.append(("imagen", [url], caption))
        return PublishResult("M2", "https://www.instagram.com/p/2/", "C2")

    def publish_reel(self, url, caption, cover=None, audio_id=None):
        self.published.append(("reel", [url], caption))
        return PublishResult("M3", "https://www.instagram.com/p/3/", "C3")

    def publish_story_video(self, url):
        self.published.append(("historia", [url], None))
        return PublishResult("S1", None, "CS")


def test_publishes_once_per_slot(settings):
    fc = FakeClient()
    now = datetime(2026, 12, 14, 13, 37, tzinfo=MAD)
    out = publish_due(settings, now, client=fc, http=OkHead())
    assert out.status == "published" and out.post_id == "hola-somos-tecubrimos"
    kind, urls, caption = fc.published[0]
    assert kind == "carrusel" and urls[0] == "https://media.example.org/media/hola-somos-tecubrimos/01.jpg"
    assert len(urls) == 5
    # segunda ejecución en la misma franja: no repite
    again = publish_due(settings, now.replace(minute=59), client=fc, http=OkHead())
    assert again.status == "idle" and len(fc.published) == 1
    assert State.load(settings.state_file).is_published("hola-somos-tecubrimos")


def test_idle_outside_slots(settings):
    out = publish_due(settings, datetime(2026, 12, 14, 9, 0, tzinfo=MAD), client=FakeClient(), http=OkHead())
    assert out.status == "idle"


def test_reel_on_saturday(settings):
    fc = FakeClient()
    out = publish_due(settings, datetime(2026, 12, 19, 11, 7, tzinfo=MAD), client=fc, http=OkHead())
    assert out.status == "published" and fc.published[0][0] == "reel"
    assert fc.published[0][1][0].endswith("/reel.mp4")
    assert fc.published[1][0] == "historia" and fc.published[1][1][0].endswith("/historia.mp4")


def test_missing_registry_key_blocks_publication(settings):
    settings.brand["empresa"]["clave_registro"] = ""
    out = publish_due(settings, datetime(2026, 12, 14, 13, 37, tzinfo=MAD), client=FakeClient(), http=OkHead())
    assert out.status == "error" and "clave_registro" in out.message


def test_unreachable_media_is_reported_and_retried_later(settings):
    class Missing:
        def head(self, url, timeout=None, allow_redirects=True):
            class R:
                status_code = 404
            return R()

    out = publish_due(settings, datetime(2026, 12, 14, 13, 37, tzinfo=MAD), client=FakeClient(), http=Missing())
    assert out.status == "error" and "desplegada" in out.message
    st = State.load(settings.state_file)
    assert st.recent_failures("hola-somos-tecubrimos") == 1 and not st.published


def test_dry_run_does_not_touch_state(settings):
    out = publish_now(settings, "espera-124-dias", dry_run=True)
    assert out.status == "dry-run" and "124 días" in out.message
    assert not settings.state_file.exists()


def test_wait_for_slot_only_before_an_uncovered_slot(settings):
    from tecubrimos.publisher import wait_for_slot

    now = datetime(2026, 12, 10, 18, 45, tzinfo=MAD)
    seconds, slot = wait_for_slot(settings, now=now, max_minutes=140)
    assert slot.key == "2026-12-10T20:30" and seconds == 105 * 60
    # demasiado pronto: no espera
    assert wait_for_slot(settings, now=now, max_minutes=60) is None
    # con una franja abierta tampoco espera: se publica ya
    assert wait_for_slot(settings, now=datetime(2026, 12, 11, 13, 40, tzinfo=MAD)) is None
    # si otra ejecución ya cubrió la franja, no espera
    st = State.load(settings.state_file)
    st.record("hola-somos-tecubrimos", "2026-12-10T20:30", "M1", None, "carrusel", now)
    st.save()
    assert wait_for_slot(settings, now=now, max_minutes=140) is None
