"""Vista previa del perfil (cuadrícula) y calendario proyectado."""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

from .content import Post
from .scheduler import DAY_NAMES, project_calendar


def grid_preview(media_root: Path, posts: list[Post], out: Path, columns: int = 3, rows: int = 4,
                 thumb_w: int = 360, gap: int = 6, newest_first: bool = True) -> Path:
    """Simula la cuadrícula del perfil (miniaturas 3:4 como el perfil actual de Instagram)."""
    selected = posts[: columns * rows]
    if newest_first:
        selected = list(reversed(selected))
    thumb_h = int(thumb_w * 4 / 3)
    W = columns * thumb_w + (columns - 1) * gap
    H = rows * thumb_h + (rows - 1) * gap
    sheet = Image.new("RGB", (W, H), (255, 255, 255))
    for i, p in enumerate(selected):
        folder = media_root / p.id
        src = folder / ("cover.jpg" if p.formato == "reel" else "01.jpg")
        if not src.exists():
            continue
        with Image.open(src) as im:
            im = im.convert("RGB")
            # recorte central a 3:4
            w, h = im.size
            target_ratio = 3 / 4
            if w / h > target_ratio:
                nw = int(h * target_ratio)
                im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
            else:
                nh = int(w / target_ratio)
                im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
            im = im.resize((thumb_w, thumb_h), Image.LANCZOS)
        r, c = divmod(i, columns)
        x, y = c * (thumb_w + gap), r * (thumb_h + gap)
        sheet.paste(im, (x, y))
        if p.formato in ("carrusel", "reel"):
            d = ImageDraw.Draw(sheet)
            # pequeño indicador de carrusel / reel en la esquina
            cx, cy = x + thumb_w - 26, y + 22
            if p.formato == "carrusel":
                d.rectangle([cx - 8, cy - 10, cx + 8, cy + 6], outline=(255, 255, 255), width=3)
                d.rectangle([cx - 13, cy - 5, cx + 3, cy + 11], outline=(255, 255, 255), width=3)
            else:
                d.polygon([(cx - 8, cy - 10), (cx - 8, cy + 10), (cx + 10, cy)], fill=(255, 255, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=90)
    return out


def calendar_rows(posts: list[Post], done: set[str], start: date, schedule: dict, days: int = 120) -> list[dict]:
    rows = []
    for slot, post in project_calendar(posts, done, start, schedule, days):
        rows.append({
            "fecha": slot.start.strftime("%Y-%m-%d"),
            "dia": DAY_NAMES[slot.start.weekday()],
            "hora": slot.start.strftime("%H:%M"),
            "id": post.id,
            "producto": post.producto,
            "formato": post.formato,
            "titulo": post.titulo,
        })
    return rows


def write_calendar(rows: list[dict], out_csv: Path) -> Path:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["fecha", "dia", "hora", "id", "producto", "formato", "titulo"])
        w.writeheader()
        w.writerows(rows)
    return out_csv
