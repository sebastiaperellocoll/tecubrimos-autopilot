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


@pytest.mark.slow
def test_reel_con_version_para_historias(settings, tmp_path):
    """Junto al reel sale historia.mp4: el mismo montaje con el enlace corto escrito y el cierre más largo."""
    import json
    import subprocess

    from tecubrimos.build import build_media

    res = build_media(settings, tmp_path / "dist", only=["reel-te-cubrimos", "copago-si-o-no"], make_video=True)
    assert res["warnings"] == []
    carpeta = tmp_path / "dist" / "media" / "reel-te-cubrimos"

    def info(nombre):
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                              str(carpeta / nombre)], capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    reel, historia = info("reel.mp4"), info("historia.mp4")
    extra = settings.brand["historias"]["segundos_cierre_extra"]
    assert abs(float(historia["format"]["duration"]) - float(reel["format"]["duration"]) - extra) < 0.15
    assert 3 <= float(historia["format"]["duration"]) <= 60          # límites de la API para historias
    video = next(s for s in historia["streams"] if s["codec_type"] == "video")
    assert (video["codec_name"], video["width"], video["height"]) == ("h264", 1080, 1920)
    assert any(s["codec_type"] == "audio" and s["codec_name"] == "aac" for s in historia["streams"])
    # Las piezas estáticas no llevan historia
    assert not (tmp_path / "dist" / "media" / "copago-si-o-no" / "historia.mp4").exists()
