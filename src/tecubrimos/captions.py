"""Construcción del texto (caption) de cada publicación de Instagram."""
from __future__ import annotations

import re

from .content import Post

MAX_CAPTION = 2200
MAX_HASHTAGS_IG = 5   # límite de Instagram desde diciembre de 2025

CTA_EMOJI = {"salud": "🩺", "vida": "🧡", "decesos": "🕊️", "baja": "💼", "marca": "👋"}


def hashtags_for(post: Post, hashtag_sets: dict, limit: int = 8) -> list[str]:
    propias = post.raw.get("etiquetas")   # las felicitaciones traen las suyas (#FelizNavidad…)
    if isinstance(propias, list) and propias:
        tags = [str(t) for t in propias]
    else:
        key = post.hashtags or post.producto
        tags = list(hashtag_sets.get(key) or hashtag_sets.get(post.producto) or [])
    tags += list(hashtag_sets.get("siempre") or [])
    clean: list[str] = []
    for t in tags:
        t = t.strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t
        if t.lower() not in {c.lower() for c in clean}:
            clean.append(t)
    return clean[: min(limit, MAX_HASHTAGS_IG)]


def cta_lines(post: Post, brand: dict, comentarios: bool = False) -> list[str]:
    """Llamada a la acción. Con `comentarios` (cuando contestar comentarios por mensaje funciona), primero
    la invitación a comentar PRECIO: en los mensajes el enlace sí se puede tocar; en el texto, no."""
    producto = brand.get("productos", {}).get(post.producto, {})
    empresa = brand.get("empresa", {})
    cta = str(post.raw.get("cta") or "").strip() or producto.get("cta") or "Calcula tu precio"
    emoji = CTA_EMOJI.get(post.producto, "👉")
    llamada = str((brand.get("comentarios") or {}).get("llamada") or "").strip()
    lines = [llamada] if comentarios and llamada else []
    lines.append(f"{emoji} {cta}: enlace en la bio.")
    oficinas = empresa.get("pie_ubicacion") or " · ".join(empresa.get("oficinas", []))
    tel = empresa.get("telefono")
    contact = []
    if tel:
        contact.append(f"📞 {tel}")
    if oficinas:
        contact.append(f"📍 {oficinas}")
    if contact:
        lines.append("  ".join(contact))
    return lines


def build_caption(post: Post, brand: dict, hashtag_sets: dict, comentarios: bool = False) -> str:
    limit = int(brand.get("instagram", {}).get("max_hashtags", 8))
    parts: list[str] = [post.gancho.strip()]
    if post.cuerpo:
        parts += ["", post.cuerpo.strip()]
    compartir = str(post.raw.get("compartir") or "").strip()
    if compartir:
        parts += ["", f"📩 {compartir}"]
    if not post.raw.get("felicitacion"):   # una felicitación no vende nada: sin llamada a la acción
        parts += [""] + cta_lines(post, brand, comentarios)
    if post.fuentes:
        parts += ["", "Fuentes: " + "; ".join(post.fuentes) + "."]
    tags = hashtags_for(post, hashtag_sets, limit)
    if tags:
        parts += ["", " ".join(tags)]
    legal = " ".join(str(brand.get("legal", {}).get("pie_texto", "")).split())
    if legal:
        parts += ["", "—", legal]
    caption = "\n".join(parts).strip()
    caption = re.sub(r"\n{3,}", "\n\n", caption)
    return caption


def caption_problems(caption: str) -> list[str]:
    problems = []
    if len(caption) > MAX_CAPTION:
        problems.append(f"texto demasiado largo: {len(caption)} caracteres (máximo {MAX_CAPTION})")
    n_tags = len(re.findall(r"(?<!\w)#\w+", caption))
    if n_tags > MAX_HASHTAGS_IG:
        problems.append(f"demasiados hashtags: {n_tags} (máximo {MAX_HASHTAGS_IG})")
    n_mentions = len(re.findall(r"(?<!\w)@\w+", caption))
    if n_mentions > 20:
        problems.append(f"demasiadas menciones: {n_mentions} (máximo 20)")
    return problems
