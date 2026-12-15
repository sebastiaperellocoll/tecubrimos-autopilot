"""Reels a partir de diapositivas verticales (1080×1920) con fundidos, usando ffmpeg.

Cada diapositiva puede ser:
  · una imagen de marca (PNG opaco), o
  · un vídeo real (clip de stock) con la diapositiva encima como capa transparente (PNG con alfa).
Los vídeos reales pasan por el «color de marca» (GRADE): negros que tiran a tinta, blancos crema y
saturación contenida, para que convivan con las piezas gráficas sin desentonar.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

W, H = 1080, 1920

# Color de marca para el vídeo real: un poco menos de saturación, sombras hacia la tinta (#1C2431)
# y luces hacia el crema (#FBF5EC).
GRADE = (
    "eq=contrast=1.03:saturation=0.84,"
    "colorbalance=rs=-0.02:bs=0.035:rh=0.03:gh=0.012:bh=-0.02,"
    "curves=r='0/0.035 1/0.985':g='0/0.045 1/0.962':b='0/0.075 1/0.925'"
)


@dataclass(frozen=True)
class ClipSpec:
    """Un vídeo de fondo para una diapositiva."""
    path: Path
    start: float = 0.0
    encuadre: float = 0.5   # 0 izquierda · 0.5 centro · 1 derecha (solo si el vídeo es horizontal)


def frame_filter(encuadre: float = 0.5, w: int = W, h: int = H) -> str:
    """Escala para cubrir w×h y recorta (centrado en vertical; en horizontal según el encuadre)."""
    x = min(max(float(encuadre), 0.0), 1.0)
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={w}:{h}:(in_w-{w})*{x:.3f}:(in_h-{h})/2,setsar=1")


def _need_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("No se encuentra ffmpeg. Instálalo (sudo apt-get install ffmpeg / brew install ffmpeg).")


def make_reel(frames: list[Path], out: Path, seconds_per_slide: float = 3.2, fade: float = 0.45,
              fps: int = 30, first_slide_extra: float = 0.6, clips: list[ClipSpec | None] | None = None,
              clip_extra: float = 0.4, durations: list[float] | None = None) -> Path:
    """Crea un MP4 H.264 + AAC (pista de audio silenciosa) apto para Reels.

    - Cada diapositiva dura `seconds_per_slide` (la primera un poco más, para el gancho; las de vídeo
      real, `clip_extra` más, porque se miran más despacio).
    - Fundido cruzado de `fade` segundos entre diapositivas.
    - `clips[i]` (opcional): vídeo de fondo de la diapositiva i; entonces frames[i] debe ser un PNG con
      transparencia (la capa de marca).
    - `durations[i]` (opcional): segundos de lectura de cada diapositiva en lugar de `seconds_per_slide`
      (ver reading_seconds); los extras de la primera y de las de vídeo se suman igual.
    """
    _need_ffmpeg()
    if not frames:
        raise ValueError("make_reel necesita al menos una imagen")
    clips = list(clips or [None] * len(frames))
    if len(clips) != len(frames):
        raise ValueError("clips debe tener un elemento por diapositiva")
    base = list(durations) if durations else [seconds_per_slide] * len(frames)
    if len(base) != len(frames):
        raise ValueError("durations debe tener un elemento por diapositiva")
    durations = [base[i] + (first_slide_extra if i == 0 else 0) + (clip_extra if clips[i] else 0)
                 for i in range(len(frames))]

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    filters: list[str] = []
    idx = 0
    for i, (f, d, clip) in enumerate(zip(frames, durations, clips)):
        if clip is None:
            cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.3f}", "-i", str(f)]
            filters.append(f"[{idx}:v]scale={W}:{H},setsar=1,format=yuv420p,fps={fps},settb=1/{fps}[v{i}]")
            idx += 1
        else:
            cmd += ["-ss", f"{clip.start:.3f}", "-t", f"{d + 1:.3f}", "-i", str(clip.path)]
            cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.3f}", "-i", str(f)]
            filters.append(
                f"[{idx}:v]{frame_filter(clip.encuadre)},fps={fps},{GRADE},"
                f"tpad=stop_mode=clone:stop_duration={d:.3f},trim=duration={d:.3f},setpts=PTS-STARTPTS[bg{i}]"
            )
            filters.append(f"[{idx + 1}:v]format=rgba[ov{i}]")
            filters.append(f"[bg{i}][ov{i}]overlay=0:0:format=auto,format=yuv420p,fps={fps},settb=1/{fps}[v{i}]")
            idx += 2
    total = sum(durations) - fade * (len(frames) - 1)
    cmd += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    audio_idx = idx

    if len(frames) == 1:
        last = "v0"
    else:
        offset = 0.0
        prev = "v0"
        for i in range(1, len(frames)):
            offset += durations[i - 1] - fade
            label = f"x{i}"
            filters.append(f"[{prev}][v{i}]xfade=transition=fade:duration={fade}:offset={offset:.3f}[{label}]")
            prev = label
        last = prev
    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", f"[{last}]", "-map", f"{audio_idx}:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M",
        "-profile:v", "high",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest",
        str(out),
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    return out


def still_frame(clip: ClipSpec, overlay_png: Path, out_png: Path, at: float = 0.8) -> Path:
    """Fotograma fijo de una diapositiva de vídeo: clip con color de marca + capa de marca encima."""
    _need_ffmpeg()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{clip.start + at:.3f}", "-i", str(clip.path),
        "-i", str(overlay_png),
        "-filter_complex", f"[0:v]{frame_filter(clip.encuadre)},{GRADE}[bg];[1:v]format=rgba[ov];[bg][ov]overlay=0:0[o]",
        "-map", "[o]", "-frames:v", "1", str(out_png),
    ]
    subprocess.run(cmd, check=True)
    return out_png
