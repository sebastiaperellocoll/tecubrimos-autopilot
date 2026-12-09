"""Enlaces al portal de cotización con parámetros UTM para medir lo que trae Instagram."""
from __future__ import annotations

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
