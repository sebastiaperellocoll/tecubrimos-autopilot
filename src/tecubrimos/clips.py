"""Vídeos reales de stock (Pexels) para los reels: catálogo, descarga y muestrario.

El catálogo vive en content/clips.yaml. Los archivos se descargan en build/clips/ (en GitHub Actions,
con caché); si un clip no está, la diapositiva se genera con el fondo de marca de siempre.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings, load_yaml

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")


@dataclass(frozen=True)
class Clip:
    id: str
    pexels: int | None = None
    archivo: str | None = None
    pagina: str | None = None
    autor: str | None = None
    descripcion: str = ""
    inicio: float = 0.0
    encuadre: float = 0.5
    productos: tuple[str, ...] = field(default_factory=tuple)

    @property
    def filename(self) -> str:
        return f"{self.id}-{self.pexels or 'local'}.mp4"

    def fingerprint(self) -> str:
        """Lo que cambia el resultado del vídeo (para la caché de piezas)."""
        return f"{self.id}|{self.pexels}|{self.archivo}|{self.inicio}|{self.encuadre}"


def clips_file(settings: Settings) -> Path:
    return settings.root / "content" / "clips.yaml"


def clips_dir(settings: Settings) -> Path:
    custom = settings.get_env("TECUBRIMOS_CLIPS_DIR")
    return Path(custom) if custom else settings.root / "build" / "clips"


def load_clips(settings: Settings) -> dict[str, Clip]:
    path = clips_file(settings)
    if not path.exists():
        return {}
    raw = (load_yaml(path) or {}).get("clips") or {}
    out: dict[str, Clip] = {}
    for cid, c in raw.items():
        c = c or {}
        out[str(cid)] = Clip(
            id=str(cid),
            pexels=int(c["pexels"]) if c.get("pexels") else None,
            archivo=c.get("archivo"),
            pagina=c.get("pagina"),
            autor=c.get("autor"),
            descripcion=str(c.get("descripcion") or ""),
            inicio=float(c.get("inicio") or 0),
            encuadre=float(c["encuadre"]) if c.get("encuadre") is not None else 0.5,
            productos=tuple(c.get("productos") or ()),
        )
    return out


def validate_clips(catalog: dict[str, Clip]) -> list[str]:
    errors = []
    for cid, c in catalog.items():
        if not (c.archivo or c.pexels):
            errors.append(f"clips.yaml: «{cid}» necesita «archivo» o «pexels»")
        if not 0 <= c.encuadre <= 1:
            errors.append(f"clips.yaml: «{cid}» tiene un encuadre fuera de 0-1")
        if c.inicio < 0:
            errors.append(f"clips.yaml: «{cid}» tiene un inicio negativo")
    return errors


def clip_path(settings: Settings, clip: Clip) -> Path:
    return clips_dir(settings) / clip.filename


def available(settings: Settings, clip: Clip) -> Path | None:
    p = clip_path(settings, clip)
    return p if p.exists() and p.stat().st_size > 10_000 else None


def used_clip_ids(posts) -> list[str]:
    seen: list[str] = []
    for post in posts:
        for s in post.slides:
            cid = s.data.get("clip")
            if cid and cid not in seen:
                seen.append(str(cid))
    return seen


# ── Descarga ───────────────────────────────────────────────────
def _get(url: str, headers: dict | None = None, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _api_file_url(clip: Clip, api_key: str) -> str | None:
    """Con la API de Pexels (opcional) elige la versión vertical más ligera que llegue a 1920 px de alto."""
    data = json.loads(_get(f"https://api.pexels.com/videos/videos/{clip.pexels}", {"Authorization": api_key}, 30))
    files = [f for f in data.get("video_files") or [] if f.get("link") and f.get("file_type") == "video/mp4"]
    if not files:
        return None
    portrait_ok = [f for f in files if (f.get("height") or 0) >= 1920 and (f.get("height") or 0) >= (f.get("width") or 0)]
    if portrait_ok:
        return min(portrait_ok, key=lambda f: f["height"])["link"]
    return max(files, key=lambda f: (f.get("height") or 0) * (f.get("width") or 0))["link"]


def _is_video(path: Path) -> bool:
    """¿Es un vídeo de verdad? (una página de error en HTML no lo es, aunque ffprobe la «lea»)."""
    if not shutil.which("ffprobe"):
        return path.stat().st_size > 200_000
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=codec_name:format=format_name,duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        info = json.loads(r.stdout or "{}")
        fmt = info.get("format") or {}
        streams = info.get("streams") or []
        return (bool(streams) and streams[0].get("codec_name") in {"h264", "hevc", "vp9", "av1", "mpeg4"}
                and any(k in fmt.get("format_name", "") for k in ("mp4", "mov", "matroska", "webm"))
                and float(fmt.get("duration") or 0) > 0.5)
    except (ValueError, TypeError):
        return False


def download_clip(settings: Settings, clip: Clip) -> tuple[bool, str]:
    """Descarga un clip si no está ya. Devuelve (ok, mensaje). Nunca lanza excepciones."""
    target = clip_path(settings, clip)
    if available(settings, clip):
        return True, "ya estaba"
    target.parent.mkdir(parents=True, exist_ok=True)
    candidates: list[tuple[str, str]] = []
    api_key = settings.get_env("PEXELS_API_KEY")
    if clip.archivo:
        candidates.append(("archivo", clip.archivo))
    if clip.pexels:
        if api_key:
            candidates.append(("api", ""))
        candidates.append(("pexels", f"https://www.pexels.com/download/video/{clip.pexels}/"))
    errors = []
    for how, url in candidates:
        try:
            if how == "api":
                url = _api_file_url(clip, api_key) or ""
                if not url:
                    raise ValueError("la API no devuelve archivos")
            data = _get(url)
            tmp = target.with_suffix(".part")
            tmp.write_bytes(data)
            if not _is_video(tmp):
                tmp.unlink(missing_ok=True)
                raise ValueError("no es un vídeo válido")
            tmp.replace(target)
            return True, f"descargado ({how}, {len(data) / 1e6:.1f} MB)"
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, OSError) as e:
            errors.append(f"{how}: {getattr(e, 'code', '') or ''} {e}".strip())
    return False, "; ".join(errors) or "sin origen"


def download_clips(settings: Settings, ids: list[str] | None = None) -> dict:
    catalog = load_clips(settings)
    ids = ids or list(catalog)
    ok, failed = [], []
    for cid in ids:
        clip = catalog.get(cid)
        if not clip:
            failed.append((cid, "no está en clips.yaml"))
            continue
        good, msg = download_clip(settings, clip)
        (ok if good else failed).append((cid, msg))
    return {"ok": ok, "failed": failed}


# ── Muestrario (para elegir clips de un vistazo) ───────────────
def contact_sheet(settings: Settings, out: Path, ids: list[str] | None = None, cols: int = 6) -> Path | None:
    """Hoja con un fotograma de cada clip descargado, ya con el color de marca y recortado a 9:16."""
    from PIL import Image, ImageDraw, ImageFont

    from .video import GRADE, frame_filter

    catalog = load_clips(settings)
    ids = ids or list(catalog)
    tiles = []
    tmp_dir = clips_dir(settings) / "_muestrario"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for cid in ids:
        clip = catalog.get(cid)
        path = available(settings, clip) if clip else None
        if not path:
            continue
        for k, t in enumerate((clip.inicio + 0.5, clip.inicio + 2.5)):
            jpg = tmp_dir / f"{cid}-{k}.jpg"
            vf = frame_filter(clip.encuadre, 360, 640) + "," + GRADE
            r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(path),
                                "-frames:v", "1", "-vf", vf, str(jpg)], capture_output=True)
            if r.returncode == 0 and jpg.exists():
                tiles.append((cid, k, jpg))
    if not tiles:
        return None
    w, h, label = 360, 640, 44
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * (h + label)), (251, 245, 236))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    for i, (cid, k, jpg) in enumerate(tiles):
        x, y = (i % cols) * w, (i // cols) * (h + label)
        with Image.open(jpg) as im:
            sheet.paste(im.convert("RGB"), (x, y))
        draw.text((x + 10, y + h + 10), f"{cid} · {k + 1}", fill=(28, 36, 49), font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=85)
    return out
