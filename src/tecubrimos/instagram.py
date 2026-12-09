"""Cliente mínimo de la API de publicación de contenido de Instagram (Graph API).

Funciona con las dos variantes de Meta:
  • Instagram API with Instagram Login  → host graph.instagram.com (recomendado)
  • Instagram API with Facebook Login   → host graph.facebook.com
Flujo: crear contenedor → esperar a que esté listo → publicar.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

import requests

TRANSIENT_CODES = {1, 2, 4, 17, 32, 341, 613}

HINTS = {
    190: "El token de acceso ha caducado o no es válido. Genera uno nuevo y actualiza el secreto IG_ACCESS_TOKEN.",
    10: "La app no tiene permiso para publicar. Revisa que el token incluya instagram_business_content_publish (o instagram_content_publish).",
    200: "Permiso denegado. La cuenta debe ser profesional (empresa) y el token debe tener permiso de publicación.",
    3: "La app no tiene acceso a esta función. Revisa la configuración del caso de uso de Instagram en Meta for Developers.",
    9004: "Instagram no pudo descargar el archivo. Comprueba que PUBLIC_BASE_URL es correcta y que la web está desplegada.",
    9007: "El contenido todavía no estaba listo para publicarse.",
    36003: "Proporción de imagen no admitida (debe estar entre 4:5 y 1.91:1 en el feed).",
    36001: "Resolución de imagen no admitida.",
}


class InstagramError(RuntimeError):
    def __init__(self, message: str, code: int | None = None, subcode: int | None = None, payload: Any = None):
        self.code = code
        self.subcode = subcode
        self.payload = payload
        hint = HINTS.get(code or -1)
        super().__init__(f"{message}" + (f" → {hint}" if hint else ""))

    @property
    def transient(self) -> bool:
        return self.code in TRANSIENT_CODES


@dataclass
class PublishResult:
    media_id: str
    permalink: str | None
    container_id: str


class InstagramClient:
    def __init__(self, ig_user_id: str, access_token: str, host: str = "graph.instagram.com",
                 version: str = "v25.0", session: Any = None, sleep: Callable[[float], None] = time.sleep,
                 mark_ai: bool = False, timeout: int = 60):
        if not access_token:
            raise InstagramError("Falta IG_ACCESS_TOKEN (configúralo como secreto).")
        self.ig_user_id = str(ig_user_id)
        self.token = access_token
        self.base = f"https://{host}/{version}"
        self.host = host
        self.session = session or requests.Session()
        self.sleep = sleep
        self.mark_ai = mark_ai
        self.timeout = timeout

    # ── HTTP ─────────────────────────────────────────────────
    def _request(self, method: str, path: str, params: dict | None = None, retries: int = 4) -> dict:
        url = path if path.startswith("http") else f"{self.base}/{path.lstrip('/')}"
        params = {k: v for k, v in (params or {}).items() if v is not None}
        params["access_token"] = self.token
        delay = 2.0
        for attempt in range(retries + 1):
            try:
                if method == "GET":
                    resp = self.session.get(url, params=params, timeout=self.timeout)
                else:
                    resp = self.session.post(url, data=params, timeout=self.timeout)
            except requests.RequestException as exc:  # red caída, timeout…
                if attempt < retries:
                    self.sleep(delay)
                    delay *= 2
                    continue
                raise InstagramError(f"Error de red llamando a Instagram: {exc}") from exc
            try:
                data = resp.json()
            except ValueError:
                data = {"raw": getattr(resp, "text", "")}
            if resp.status_code < 400 and "error" not in data:
                return data
            err = data.get("error", {}) if isinstance(data, dict) else {}
            code = err.get("code")
            exc = InstagramError(
                f"Instagram respondió {resp.status_code}: {err.get('message') or data}",
                code=code, subcode=err.get("error_subcode"), payload=data,
            )
            if (resp.status_code >= 500 or exc.transient or err.get("is_transient")) and attempt < retries:
                self.sleep(delay)
                delay *= 2
                continue
            raise exc
        raise InstagramError("No se pudo completar la llamada a Instagram")

    # ── Contenedores ─────────────────────────────────────────
    def _ai(self) -> dict:
        return {"is_ai_generated": "true"} if self.mark_ai else {}

    def create_image(self, image_url: str, caption: str | None = None, carousel_item: bool = False,
                     story: bool = False) -> str:
        params = {"image_url": image_url, **self._ai()}
        if carousel_item:
            params["is_carousel_item"] = "true"
        elif story:
            params["media_type"] = "STORIES"
        else:
            params["caption"] = caption
        return self._request("POST", f"{self.ig_user_id}/media", params)["id"]

    def create_carousel(self, children: list[str], caption: str) -> str:
        if not 2 <= len(children) <= 10:
            raise InstagramError(f"Un carrusel necesita entre 2 y 10 elementos (tiene {len(children)})")
        params = {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption}
        return self._request("POST", f"{self.ig_user_id}/media", params)["id"]

    def create_reel(self, video_url: str, caption: str, cover_url: str | None = None, share_to_feed: bool = True) -> str:
        params = {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true" if share_to_feed else "false",
            "cover_url": cover_url,
            **self._ai(),
        }
        return self._request("POST", f"{self.ig_user_id}/media", params)["id"]

    def wait_ready(self, container_id: str, timeout: float = 600, interval: float = 5) -> None:
        waited = 0.0
        while True:
            data = self._request("GET", container_id, {"fields": "status_code,status"})
            status = data.get("status_code")
            if status in ("FINISHED", "PUBLISHED"):
                return
            if status in ("ERROR", "EXPIRED"):
                raise InstagramError(f"El contenedor {container_id} terminó en {status}: {data.get('status')}")
            if waited >= timeout:
                raise InstagramError(f"El contenedor {container_id} no estuvo listo en {int(timeout)} s (estado {status})")
            self.sleep(interval)
            waited += interval

    def publish_container(self, container_id: str) -> str:
        return self._request("POST", f"{self.ig_user_id}/media_publish", {"creation_id": container_id})["id"]

    def permalink(self, media_id: str) -> str | None:
        try:
            return self._request("GET", media_id, {"fields": "permalink"}).get("permalink")
        except InstagramError:
            return None

    # ── Publicación completa ─────────────────────────────────
    def publish_image(self, image_url: str, caption: str) -> PublishResult:
        cid = self.create_image(image_url, caption)
        self.wait_ready(cid, timeout=180, interval=3)
        mid = self.publish_container(cid)
        return PublishResult(mid, self.permalink(mid), cid)

    def publish_carousel(self, image_urls: list[str], caption: str) -> PublishResult:
        children = []
        for url in image_urls:
            child = self.create_image(url, carousel_item=True)
            self.wait_ready(child, timeout=180, interval=3)
            children.append(child)
        cid = self.create_carousel(children, caption)
        self.wait_ready(cid, timeout=180, interval=3)
        mid = self.publish_container(cid)
        return PublishResult(mid, self.permalink(mid), cid)

    def publish_reel(self, video_url: str, caption: str, cover_url: str | None = None) -> PublishResult:
        cid = self.create_reel(video_url, caption, cover_url)
        self.wait_ready(cid, timeout=900, interval=10)
        mid = self.publish_container(cid)
        return PublishResult(mid, self.permalink(mid), cid)

    def publish_story(self, image_url: str) -> PublishResult:
        cid = self.create_image(image_url, story=True)
        self.wait_ready(cid, timeout=180, interval=3)
        mid = self.publish_container(cid)
        return PublishResult(mid, None, cid)

    # ── Utilidades ───────────────────────────────────────────
    def publishing_limit(self) -> dict:
        return self._request("GET", f"{self.ig_user_id}/content_publishing_limit", {"fields": "config,quota_usage"})

    def whoami(self) -> dict:
        return self._request("GET", self.ig_user_id, {"fields": "id,username"})

    def me(self) -> dict:
        """Con «Instagram Login»: devuelve user_id y username del token (para rellenar IG_USER_ID)."""
        return self._request("GET", "me", {"fields": "user_id,username"})


def refresh_instagram_token(token: str, session: Any = None, timeout: int = 30) -> dict:
    """Renueva un token de larga duración de «Instagram API with Instagram Login» (válido 60 días).

    Devuelve {"access_token", "token_type", "expires_in"}. El token debe tener al menos 24 h.
    """
    session = session or requests.Session()
    resp = session.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": token},
        timeout=timeout,
    )
    data = resp.json()
    if resp.status_code >= 400 or "access_token" not in data:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        raise InstagramError(f"No se pudo renovar el token: {err.get('message') or data}", code=err.get("code"))
    return data
