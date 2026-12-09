"""Genera el logotipo de Te Cubrimos (texto convertido a trazos) a partir de Fraunces.

Concepto: un arco cálido, como un paraguas o un tejado, que cubre la palabra «te».
Tú, cubierto. El arco lleva el degradado ocre → brasa de la marca.

Uso:  python brand/build_logo.py
Salida:
  brand/logo.svg          logotipo horizontal para fondos claros
  brand/logo-cream.svg    logotipo horizontal para fondos oscuros
  brand/symbol.svg        emblema («te» bajo el arco) en cuadrado redondeado: favicon, iconos
  brand/avatar.svg        foto de perfil 1080×1080
  brand/avatar-instagram.png  (si hay Playwright instalado)

No hace falta volver a ejecutarlo salvo que quieras cambiar el diseño del logo.
Requiere: fonttools y brotli (pip install fonttools brotli).
"""
from __future__ import annotations

import math
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
FONT = HERE / "fonts" / "fraunces-latin-full-normal.woff2"

INK = "#1C2431"
CREAM = "#FBF5EC"
EMBER = "#E2643A"
OCHRE = "#F2B14C"

WORD = "te cubrimos"
COVERED = "te"       # la palabra que queda bajo el arco
TRACKING = -0.012    # espaciado entre letras, en fracción del cuerpo
EXTRA_SPACE = 0.12   # aire extra entre «te» y «cubrimos» para que el arco respire

# Geometría del arco, en fracciones del cuerpo (em)
ARC_STROKE = 0.095   # grosor del trazo, parecido al de las astas de las letras
ARC_GAP = 0.070      # aire mínimo entre el arco y las letras
ARC_OVERHANG = 0.085 # cuánto sobresale el arco por cada lado de «te»
ARC_RISE = 0.30      # flecha del arco / anchura (0.5 sería medio círculo)


def load_instance() -> TTFont:
    font = TTFont(str(FONT))
    axes = {a.axisTag for a in font["fvar"].axes}
    loc = {"wght": 600, "opsz": 144}
    if "SOFT" in axes:
        loc["SOFT"] = 100
    if "WONK" in axes:
        loc["WONK"] = 0
    return instantiateVariableFont(font, loc, inplace=False)


def glyph_paths(font: TTFont, text: str):
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    hmtx = font["hmtx"]
    x = 0.0
    parts = []
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        # Las fuentes tienen el eje Y hacia arriba; SVG hacia abajo.
        gs[name].draw(TransformPen(pen, (1, 0, 0, -1, x, 0)))
        bp = BoundsPen(gs)
        gs[name].draw(bp)
        rec = RecordingPen()
        gs[name].draw(rec)
        pts = [(x + px, py) for _, args in rec.value for (px, py) in args]
        parts.append({"ch": ch, "d": pen.getCommands(), "x": x, "bounds": bp.bounds, "adv": hmtx[name][0], "pts": pts})
        x += hmtx[name][0] + TRACKING * upm + (EXTRA_SPACE * upm if ch == " " else 0)
    return parts, upm


def ink_box(parts):
    boxes = [(p["x"] + p["bounds"][0], p["bounds"][1], p["x"] + p["bounds"][2], p["bounds"][3]) for p in parts if p["bounds"]]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def arc_over(parts, upm):
    """Arco que cubre las primeras letras (COVERED) sin tocarlas. Coordenadas de fuente (Y hacia arriba)."""
    covered = parts[: len(COVERED)]
    x_min, _, x_max, _ = ink_box(covered)
    sw = ARC_STROKE * upm
    x0 = x_min - ARC_OVERHANG * upm
    x1 = x_max + ARC_OVERHANG * upm
    chord = x1 - x0
    rise = ARC_RISE * chord
    radius = (chord * chord / 4 + rise * rise) / (2 * rise)
    cx = (x0 + x1) / 2
    inner = radius - sw / 2
    pts = [pt for p in covered for pt in p["pts"]]
    # Altura mínima de los extremos para que el borde interior del arco pase por encima de todo con aire
    y_end = max(py + ARC_GAP * upm - rise + radius - math.sqrt(inner * inner - (px - cx) ** 2)
                for px, py in pts if abs(px - cx) < inner)
    return {"x0": x0, "x1": x1, "y_end": y_end, "r": radius, "sw": sw, "top": y_end + rise + sw / 2}


def arc_svg(arc, stroke: str) -> str:
    y = -arc["y_end"]
    return (f'<path d="M{arc["x0"]:.1f} {y:.1f} A{arc["r"]:.1f} {arc["r"]:.1f} 0 0 1 {arc["x1"]:.1f} {y:.1f}" '
            f'fill="none" stroke="{stroke}" stroke-width="{arc["sw"]:.1f}" stroke-linecap="round"/>')


def gradient(arc, gid: str = "arco") -> str:
    return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{arc["x0"]:.1f}" y1="0" x2="{arc["x1"]:.1f}" y2="0">'
            f'<stop offset="0" stop-color="{OCHRE}"/><stop offset="1" stop-color="{EMBER}"/></linearGradient>')


def view_box(parts, arc, upm):
    x_min, y_min, x_max, y_max = ink_box(parts)
    left = min(x_min, arc["x0"] - arc["sw"] / 2)
    right = max(x_max, arc["x1"] + arc["sw"] / 2)
    top = max(y_max, arc["top"])
    pad = upm * 0.04
    return (left - pad, -top - pad, (right - left) + 2 * pad, (top - y_min) + 2 * pad)


def build():
    font = load_instance()
    parts, upm = glyph_paths(font, WORD)
    arc = arc_over(parts, upm)
    vb = view_box(parts, arc, upm)
    d_all = " ".join(p["d"] for p in parts if p["d"])

    def wordmark(fill: str, gid: str) -> str:
        return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb[0]:.1f} {vb[1]:.1f} {vb[2]:.1f} {vb[3]:.1f}" role="img" aria-label="Te Cubrimos">
  <defs>{gradient(arc, gid)}</defs>
  {arc_svg(arc, f"url(#{gid})")}
  <path fill="{fill}" d="{d_all}"/>
</svg>
"""

    # Cada archivo usa un id de degradado distinto por si se incrustan varios en la misma página
    (HERE / "logo.svg").write_text(wordmark(INK, "tc-arco-tinta"), encoding="utf-8")
    (HERE / "logo-cream.svg").write_text(wordmark(CREAM, "tc-arco-crema"), encoding="utf-8")

    # Emblema: solo «te» bajo el arco
    em_parts = parts[: len(COVERED)]
    em_vb = view_box(em_parts, arc, upm)
    d_em = " ".join(p["d"] for p in em_parts if p["d"])

    def placed(box: float, cx: float, cy: float, fill: str, gid: str) -> str:
        """Emblema escalado para caber en un cuadrado de lado «box» centrado en (cx, cy)."""
        scale = box / max(em_vb[2], em_vb[3])
        tx = cx - (em_vb[0] + em_vb[2] / 2) * scale
        ty = cy - (em_vb[1] + em_vb[3] / 2) * scale
        return (f'<g transform="translate({tx:.2f} {ty:.2f}) scale({scale:.5f})">'
                f'{arc_svg(arc, f"url(#{gid})")}<path fill="{fill}" d="{d_em}"/></g>')

    symbol = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="Te Cubrimos">
  <defs>{gradient(arc, "tc-arco-simbolo")}</defs>
  <rect width="100" height="100" rx="24" fill="{INK}"/>
  {placed(70, 50, 51, CREAM, "tc-arco-simbolo")}
</svg>
"""
    (HERE / "symbol.svg").write_text(symbol, encoding="utf-8")

    W = 1080
    avatar = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {W}" width="{W}" height="{W}">
  <defs>
    {gradient(arc, "tc-arco-avatar")}
    <radialGradient id="tc-fondo-avatar" cx="50%" cy="46%" r="60%">
      <stop offset="0" stop-color="#2A3446"/>
      <stop offset="1" stop-color="{INK}"/>
    </radialGradient>
  </defs>
  <rect width="{W}" height="{W}" fill="url(#tc-fondo-avatar)"/>
  {placed(W * 0.56, W / 2, W * 0.505, CREAM, "tc-arco-avatar")}
</svg>
"""
    (HERE / "avatar.svg").write_text(avatar, encoding="utf-8")
    written = ["logo.svg", "logo-cream.svg", "symbol.svg", "avatar.svg"]
    if render_png(HERE / "avatar.svg", HERE / "avatar-instagram.png", W):
        written.append("avatar-instagram.png")
    print("Logo generado:", ", ".join(written))


def render_png(svg: Path, png: Path, size: int) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    html = svg.with_suffix(".tmp.html")
    html.write_text(f'<!doctype html><html><body style="margin:0">{svg.read_text(encoding="utf-8")}</body></html>', encoding="utf-8")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": size, "height": size})
            page.goto(html.resolve().as_uri())
            page.screenshot(path=str(png))
            browser.close()
    finally:
        html.unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    build()
