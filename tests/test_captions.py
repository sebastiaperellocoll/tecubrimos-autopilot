import re

from tecubrimos.captions import build_caption, caption_problems
from tecubrimos.config import load_yaml
from tecubrimos.content import load_posts


def test_all_captions_fit_instagram_limits(settings):
    tags = load_yaml(settings.hashtags_file)
    for p in load_posts(settings.content_file):
        cap = build_caption(p, settings.brand, tags)
        assert caption_problems(cap) == [], p.id
        assert cap.startswith(p.gancho)
        assert "Correduría de Seguros" in cap  # identificación del distribuidor
        assert "IBS050MA" in cap               # clave de registro
        assert "enlace en la bio" in cap
        n_tags = len(re.findall(r"(?<!\w)#\w+", cap))
        assert 1 <= n_tags <= settings.brand["instagram"]["max_hashtags"]


def test_sources_are_listed(settings):
    tags = load_yaml(settings.hashtags_file)
    post = next(p for p in load_posts(settings.content_file) if p.id == "espera-105-dias")
    assert "Fuentes: Ministerio de Sanidad" in build_caption(post, settings.brand, tags)
