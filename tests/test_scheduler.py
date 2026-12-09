from datetime import date, datetime
from zoneinfo import ZoneInfo

from tecubrimos.content import load_posts
from tecubrimos.scheduler import next_post, open_slot, project_calendar

MAD = ZoneInfo("Europe/Madrid")


def test_open_slot_winter_and_summer(settings):
    sch = settings.schedule
    # lunes de invierno, 13:37 → franja de 13:30 abierta
    slot = open_slot(datetime(2027, 1, 11, 13, 37, tzinfo=MAD), sch)
    assert slot and slot.key == "2027-01-11T13:30"
    # mismo lunes 12:00 → nada
    assert open_slot(datetime(2027, 1, 11, 12, 0, tzinfo=MAD), sch) is None
    # lunes de verano (horario de verano): sigue siendo 13:30 en Mallorca
    utc = datetime(2027, 6, 14, 11, 37, tzinfo=ZoneInfo("UTC"))
    slot = open_slot(utc, sch)
    assert slot and slot.key == "2027-06-14T13:30"
    # fuera de la ventana de 90 minutos
    assert open_slot(datetime(2027, 1, 11, 15, 5, tzinfo=MAD), sch) is None


def test_paused_days(settings):
    assert open_slot(datetime(2026, 12, 25, 13, 40, tzinfo=MAD), settings.schedule) is None


def test_saturday_only_reels(settings):
    posts = load_posts(settings.content_file)
    slot = open_slot(datetime(2027, 1, 9, 11, 10, tzinfo=MAD), settings.schedule)
    assert slot.formats == ("reel",)
    assert next_post(posts, set(), slot.start.date(), slot.formats).formato == "reel"


def test_seasonal_posts_wait_for_their_window(settings):
    posts = load_posts(settings.content_file)
    p = next_post(posts, set(), date(2026, 12, 14), ("imagen", "carrusel"))
    assert p.id == "hola-somos-tecubrimos"
    p = next_post(posts, {"hola-somos-tecubrimos"}, date(2026, 12, 18), ("imagen", "carrusel"))
    assert p.id == "navidad-tranquilidad"


def test_calendar_places_everything_once(settings):
    posts = load_posts(settings.content_file)
    cal = project_calendar(posts, set(), date(2026, 12, 14), settings.schedule, days=200)
    ids = [p.id for _, p in cal]
    assert len(ids) == len(set(ids)) == len(posts)
