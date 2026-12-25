from datetime import date, datetime
from zoneinfo import ZoneInfo

from tecubrimos.content import load_posts
from tecubrimos.scheduler import next_post, open_slot, project_calendar, upcoming_slot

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
    # si GitHub lanza tarde el publicador, la franja sigue abierta 3 horas…
    slot = open_slot(datetime(2027, 1, 11, 16, 25, tzinfo=MAD), sch)
    assert slot and slot.key == "2027-01-11T13:30"
    # …y después se cierra
    assert open_slot(datetime(2027, 1, 11, 16, 35, tzinfo=MAD), sch) is None


def test_upcoming_slot_for_early_runs(settings):
    sch = settings.schedule
    # jueves 18:45: la franja de las 20:30 empieza dentro de 105 minutos
    slot = upcoming_slot(datetime(2026, 12, 10, 18, 45, tzinfo=MAD), sch, 140)
    assert slot and slot.key == "2026-12-10T20:30"
    assert upcoming_slot(datetime(2026, 12, 10, 18, 45, tzinfo=MAD), sch, 60) is None
    # una franja ya empezada no es «próxima»
    assert upcoming_slot(datetime(2026, 12, 10, 20, 35, tzinfo=MAD), sch, 140) is None
    # viernes por la mañana: la de las 13:30
    slot = upcoming_slot(datetime(2026, 12, 11, 11, 30, tzinfo=MAD), sch, 140)
    assert slot and slot.key == "2026-12-11T13:30"
    # día en pausa (Nochevieja, jueves de reel): no hay nada que esperar
    assert upcoming_slot(datetime(2026, 12, 31, 19, 0, tzinfo=MAD), sch, 140) is None


def test_paused_days(settings):
    assert open_slot(datetime(2026, 12, 31, 20, 40, tzinfo=MAD), settings.schedule) is None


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
    # todas salen una sola vez, menos los borradores, que no se programan
    assert len(ids) == len(set(ids)) == len([p for p in posts if not p.borrador])



def test_borradores_nunca_se_programan(settings):
    posts = load_posts(settings.content_file)
    dia = date(2026, 12, 14)
    primera = next_post(posts, set(), dia, ("imagen", "carrusel"))
    primera.borrador = True
    # mientras sea un borrador, la franja se la lleva la siguiente pieza
    assert next_post(posts, set(), dia, ("imagen", "carrusel")).id != primera.id
    assert primera.id not in {p.id for _, p in project_calendar(posts, set(), dia, settings.schedule, days=200)}
    primera.borrador = False
    assert next_post(posts, set(), dia, ("imagen", "carrusel")).id == primera.id
