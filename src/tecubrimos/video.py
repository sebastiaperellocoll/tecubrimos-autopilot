"""Reels a partir de diapositivas verticales (1080×1920) con fundidos, usando ffmpeg."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def make_reel(frames: list[Path], out: Path, seconds_per_slide: float = 3.2, fade: float = 0.45,
              fps: int = 30, first_slide_extra: float = 0.6) -> Path:
    """Crea un MP4 H.264 + AAC (pista de audio silenciosa) apto para Reels.

    - Cada diapositiva dura `seconds_per_slide` (la primera un poco más, para el gancho).
    - Fundido cruzado de `fade` segundos entre diapositivas.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("No se encuentra ffmpeg. Instálalo (sudo apt-get install ffmpeg / brew install ffmpeg).")
    if not frames:
        raise ValueError("make_reel necesita al menos una imagen")
    durations = [seconds_per_slide + (first_slide_extra if i == 0 else 0) for i in range(len(frames))]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for f, d in zip(frames, durations):
        cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.3f}", "-i", str(f)]
    total = sum(durations) - fade * (len(frames) - 1)
    cmd += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]

    filters = []
    for i in range(len(frames)):
        filters.append(f"[{i}:v]scale=1080:1920,setsar=1,format=yuv420p,fps={fps}[v{i}]")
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
    audio_idx = len(frames)
    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", f"[{last}]", "-map", f"{audio_idx}:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest",
        str(out),
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    return out
