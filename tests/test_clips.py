import shutil
import subprocess

import pytest
from PIL import Image, ImageStat

from tecubrimos.clips import available, download_clip, load_clips, used_clip_ids, validate_clips
from tecubrimos.config import load_yaml
from tecubrimos.content import load_posts, post_from_dict, validate_posts

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="hace falta ffmpeg")


def _fake_clip(path, size="720x1280", seconds=6):
    """Vídeo sintético (barras de prueba en movimiento) para no depender de internet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"testsrc2=size={size}:rate=25", "-t", str(seconds), "-pix_fmt", "yuv420p", str(path)],
                   check=True)
    return path


def _settings_with_clips(project, clips_dir):
    from tecubrimos.config import load_settings

    return load_settings(project, env={"PUBLIC_BASE_URL": "https://media.example.org",
                                       "TECUBRIMOS_CLIPS_DIR": str(clips_dir)})


def test_catalogo_y_reels_con_clips_validos(settings):
    catalog = load_clips(settings)
    assert catalog and validate_clips(catalog) == []
    posts = load_posts(settings.content_file)
    assert validate_posts(posts, load_yaml(settings.hashtags_file), clips=catalog) == []
    usados = used_clip_ids(posts)
    assert usados and all(c in catalog for c in usados)
    # Cada clip guarda su origen (licencia Pexels: autor y página)
    for c in catalog.values():
        assert c.pexels and c.pagina and c.autor and c.archivo.startswith("https://videos.pexels.com/")


def test_clip_solo_en_reels_y_del_catalogo():
    base = {"producto": "vida", "texto": {"gancho": "Hola"},
            "diapositivas": [{"plantilla": "portada", "titulo": "A", "clip": "no-existe"},
                             {"plantilla": "cta"}]}
    carrusel = post_from_dict({"id": "prueba-carrusel", "formato": "carrusel", **base})
    reel = post_from_dict({"id": "prueba-reel", "formato": "reel", **base})
    errores = validate_posts([carrusel, reel], clips={"otro": object()})
    assert any("solo se usa en reels" in e for e in errores)
    assert any("no está en content/clips.yaml" in e for e in errores)


@ffmpeg
def test_descarga_valida_el_video_y_no_repite(project, tmp_path, monkeypatch):
    import tecubrimos.clips as clips_mod

    settings = _settings_with_clips(project, tmp_path / "clips")
    clip = load_clips(settings)["familia-puzle"]
    data = _fake_clip(tmp_path / "origen.mp4").read_bytes()
    llamadas = []

    def fake_get(url, headers=None, timeout=120):
        llamadas.append(url)
        return data

    monkeypatch.setattr(clips_mod, "_get", fake_get)
    ok, msg = download_clip(settings, clip)
    assert ok and "descargado" in msg and llamadas == [clip.archivo]
    assert available(settings, clip)
    ok, msg = download_clip(settings, clip)
    assert ok and msg == "ya estaba" and len(llamadas) == 1

    # Si lo que llega no es un vídeo (p. ej. una página de error), no se guarda y se prueba otra vía
    otro = load_clips(settings)["reloj-arena"]
    monkeypatch.setattr(clips_mod, "_get", lambda url, headers=None, timeout=120: b"<html>403</html>" * 2000)
    ok, msg = download_clip(settings, otro)
    assert not ok and "archivo" in msg and "pexels" in msg
    assert not available(settings, otro)


@ffmpeg
def test_la_huella_cambia_cuando_llega_el_clip(project, tmp_path):
    from tecubrimos.build import _digest

    settings = _settings_with_clips(project, tmp_path / "clips")
    post = next(p for p in load_posts(settings.content_file) if p.id == "reel-3-errores-vida")
    antes = _digest(post, settings)
    clip = load_clips(settings)["familia-puzle"]
    _fake_clip(tmp_path / "clips" / clip.filename)
    assert _digest(post, settings) != antes


@ffmpeg
@pytest.mark.slow
def test_reel_con_video_real_de_fondo(project, tmp_path):
    pytest.importorskip("playwright")
    from tecubrimos.build import build_media

    settings = _settings_with_clips(project, tmp_path / "clips")
    catalog = load_clips(settings)
    post = next(p for p in load_posts(settings.content_file) if p.id == "reel-3-errores-vida")
    ids = [s.data["clip"] for s in post.slides if s.data.get("clip")]
    for i, cid in enumerate(ids):
        # uno horizontal para probar el recorte a 9:16
        _fake_clip(tmp_path / "clips" / catalog[cid].filename, size="1280x720" if i == 1 else "720x1280")

    res = build_media(settings, tmp_path / "dist", only=[post.id], make_video=True)
    assert res["warnings"] == [] and res["notes"] == []
    out = tmp_path / "dist" / "media" / post.id
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height:format=duration",
                            "-of", "default=nw=1", str(out / "reel.mp4")], capture_output=True, text=True).stdout
    assert "width=1080" in probe and "height=1920" in probe
    duracion = float(probe.split("duration=")[1].split()[0])
    assert 15 < duracion < 20
    portada = Image.open(out / "cover.jpg")
    assert portada.size == (1080, 1920)
    # La portada lleva el vídeo debajo (no es un fondo plano ni negro)
    assert ImageStat.Stat(portada.convert("L").crop((0, 400, 1080, 900))).stddev[0] > 20

    # Sin el clip, la diapositiva sale con el fondo de marca y queda anotado
    for f in (tmp_path / "clips").glob("familia-puzle-*"):
        f.unlink()
    res = build_media(settings, tmp_path / "dist2", only=[post.id], make_video=False)
    assert any("familia-puzle" in n for n in res["notes"]) and res["warnings"] == []
