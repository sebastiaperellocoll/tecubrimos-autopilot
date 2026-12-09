from urllib.parse import parse_qs, urlsplit

from tecubrimos.links import bio_link, portal_url, with_params


def test_portal_url_has_utms(settings):
    url = portal_url(settings.brand, "salud", content="post-1")
    q = parse_qs(urlsplit(url).query)
    assert q["utm_source"] == ["instagram"]
    assert q["utm_medium"] == ["social"]
    assert q["utm_campaign"] == ["tecubrimos_salud"]
    assert q["utm_content"] == ["post-1"]


def test_existing_query_is_kept():
    url = with_params("https://portal.example.com/tarificar?ramo=salud", {"utm_source": "instagram"})
    q = parse_qs(urlsplit(url).query)
    assert q == {"ramo": ["salud"], "utm_source": ["instagram"]}


def test_bio_link(settings):
    assert bio_link(settings.brand).endswith("utm_source=instagram&utm_medium=social&utm_campaign=bio")
