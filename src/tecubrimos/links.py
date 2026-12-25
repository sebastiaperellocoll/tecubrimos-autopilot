"""Enlaces al portal de cotización con parámetros UTM para medir lo que trae Instagram."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def with_params(url: str, params: dict[str, str | None]) -> str:
    """Añade parámetros a una URL sin duplicar ni borrar los que ya tenga."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    for key, value in params.items():
        if value:
            query[key] = value
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def portal_url(brand: dict, product: str = "general", *, content: str | None = None,
               campaign: str | None = None, medium: str | None = None, source: str | None = None) -> str:
    portal = brand.get("portal", {})
    base = portal.get(product) or portal.get("general")
    if not base:
        raise ValueError("No hay URL de portal configurada en config/brand.yaml → portal")
    utm = brand.get("utm", {})
    prefix = utm.get("campaign_prefix", "tecubrimos")
    return with_params(base, {
        "utm_source": source or utm.get("source", "instagram"),
        "utm_medium": medium or utm.get("medium", "social"),
        "utm_campaign": campaign or f"{prefix}_{product}",
        "utm_content": content,
    })


def bio_link(brand: dict) -> str:
    """URL que debes poner en la biografía de Instagram (la web de enlace de la marca)."""
    web = brand.get("marca", {}).get("web", "").rstrip("/") + "/"
    return with_params(web, {"utm_source": "instagram", "utm_medium": "social", "utm_campaign": "bio"})


# ── Enlaces cortos (tecubrimos.com/salud…) e historias ─────────────────────
RUTA_CORTA_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,29}$")


def web_host(brand: dict) -> str:
    """«tecubrimos.com» (dominio de la web de la marca, sin «www.»)."""
    host = urlsplit(str(brand.get("marca", {}).get("web") or "")).hostname or ""
    return host[4:] if host.startswith("www.") else host


def short_links(brand: dict) -> dict[str, str]:
    """Ruta corta → destino. El destino es una URL completa (tarificador con UTM de historia) o una ruta
    de la propia web que empieza por «/». Lanza ValueError si la configuración no es válida."""
    raw = brand.get("enlaces_cortos") or {}
    if not isinstance(raw, dict):
        raise ValueError("enlaces_cortos (config/brand.yaml) debe ser una lista «ruta: destino»")
    portal = brand.get("portal") or {}
    out: dict[str, str] = {}
    for ruta, destino in raw.items():
        ruta, destino = str(ruta).strip(), str(destino or "").strip()
        if not RUTA_CORTA_RE.match(ruta):
            raise ValueError(f"enlaces_cortos: «{ruta}» no vale como ruta (minúsculas, números y guiones)")
        if destino.startswith("portal:"):
            clave = destino.split(":", 1)[1].strip()
            if clave not in portal:
                raise ValueError(f"enlaces_cortos.{ruta}: no hay «{clave}» en portal")
            out[ruta] = portal_url(brand, clave, medium="historia", content="enlace-corto")
        elif destino and not destino.startswith(("/", "http:", "https:", "//")) and ".." not in destino:
            out[ruta] = "/" + destino
        else:
            raise ValueError(f"enlaces_cortos.{ruta}: el destino debe ser «portal:<producto>» o una página "
                             "de la web sin la barra del principio (p. ej. «presupuesto/»)")
    return out


def short_link_text(brand: dict, ruta: str) -> str:
    """Cómo se escribe el enlace corto en las piezas: «tecubrimos.com/salud»."""
    return f"{web_host(brand)}/{ruta}"


def story_link(post, brand: dict) -> dict | None:
    """Enlace con el que se sube la pieza a historias, o None si esta pieza no va a historias.

    Devuelve {"ruta", "texto", "destino", "palabra", "pista"}. Lanza ValueError si la pieza pide un
    enlace corto que no existe.
    """
    cfg = brand.get("historias") or {}
    propia = post.raw.get("historia")
    if not cfg.get("activa") or propia is False or post.formato not in (cfg.get("formatos") or ["reel"]):
        return None
    if post.raw.get("felicitacion"):
        # Las felicitaciones van a historias tal cual, sin enlace: no anuncian ningún producto.
        return {"ruta": None, "texto": None, "destino": None, "palabra": None, "pista": None}
    propia = propia if isinstance(propia, dict) else {}
    ruta = ruta_enlace(post, brand)
    enlaces = short_links(brand)
    if ruta not in enlaces:
        raise ValueError(f"[{post.id}] historia: no hay enlace corto «{ruta or '?'}» en enlaces_cortos")
    palabra = ruta.upper().replace("-", " ")
    pista = str(propia.get("pista") or cfg.get("pista") or "").replace("{palabra}", palabra).strip()
    return {"ruta": ruta, "texto": short_link_text(brand, ruta), "destino": enlaces[ruta],
            "palabra": palabra, "pista": pista or None}


def ruta_enlace(post, brand: dict) -> str:
    """Enlace corto que corresponde a una pieza: el de «historia: {enlace: …}» o el de su producto
    (historias.enlace en config/brand.yaml). Vale para cualquier formato, vaya o no a historias."""
    propia = post.raw.get("historia")
    propia = propia if isinstance(propia, dict) else {}
    cfg = brand.get("historias") or {}
    return str(propia.get("enlace") or (cfg.get("enlace") or {}).get(post.producto) or "").strip()


def enlace_directo(post, brand: dict, medio: str = "mensaje") -> str | None:
    """URL completa, para tocar, al tarificador de la pieza (o a su página de pedir precio), marcada con
    el medio por el que llega (utm_medium o «desde»). None si la pieza no tiene enlace corto."""
    raw = str((brand.get("enlaces_cortos") or {}).get(ruta_enlace(post, brand)) or "").strip()
    if not raw:
        return None
    if raw.startswith("portal:"):
        return portal_url(brand, raw.split(":", 1)[1].strip(), medium=medio, content=post.id)
    web = str(brand.get("marca", {}).get("web") or "").rstrip("/")
    parts = urlsplit(f"{web}/{raw.lstrip('/')}")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "desde"]
    query.append(("desde", f"{medio}-{post.id}"))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
