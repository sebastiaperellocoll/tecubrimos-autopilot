from datetime import date

from tecubrimos.config import load_yaml
from tecubrimos.content import load_posts, post_from_dict, validate_posts, window_contains


def test_real_queue_is_valid(settings):
    posts = load_posts(settings.content_file)
    assert len(posts) >= 50
    assert validate_posts(posts, load_yaml(settings.hashtags_file)) == []


def test_window_full_dates():
    assert window_contains("2026-12-26", "2027-01-25", date(2027, 1, 2))
    assert not window_contains("2026-12-26", "2027-01-25", date(2027, 1, 26))
    assert not window_contains("2026-12-26", None, date(2026, 12, 25))


def test_window_yearly_and_wrap():
    assert window_contains("02-08", "02-14", date(2031, 2, 10))
    assert not window_contains("02-08", "02-14", date(2031, 2, 15))
    # cruza fin de año
    assert window_contains("12-27", "01-08", date(2027, 1, 3))
    assert window_contains("12-27", "01-08", date(2026, 12, 30))
    assert not window_contains("12-27", "01-08", date(2027, 1, 9))


def test_validation_catches_errors():
    bad = post_from_dict({
        "id": "X mal", "producto": "coches", "formato": "carrusel",
        "diapositivas": [{"plantilla": "dato"}],
        "texto": {"gancho": ""},
    })
    errors = " | ".join(validate_posts([bad], {}))
    assert "id no válido" in errors
    assert "producto" in errors
    assert "entre 2 y 10" in errors
    assert "gancho" in errors
    assert "cifra" in errors
