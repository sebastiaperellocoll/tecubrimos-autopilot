import pytest
from PIL import Image

playwright = pytest.importorskip("playwright")


@pytest.mark.slow
def test_render_carousel_and_reel(settings, tmp_path):
    from tecubrimos.build import build_media

    res = build_media(settings, tmp_path / "dist", only=["copago-si-o-no", "reel-te-cubrimos"], make_video=True)
    assert res["posts"] == 2 and res["warnings"] == []
    img = Image.open(tmp_path / "dist" / "media" / "copago-si-o-no" / "01.jpg")
    assert img.size == (1080, 1350) and img.format == "JPEG"
    reel = tmp_path / "dist" / "media" / "reel-te-cubrimos"
    assert (reel / "reel.mp4").stat().st_size > 50_000
    assert Image.open(reel / "cover.jpg").size == (1080, 1920)
