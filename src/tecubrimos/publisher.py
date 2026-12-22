"""Orquestación: decide qué toca publicar ahora y lo publica en Instagram."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import requests

from .captions import build_caption, caption_problems
from .config import Settings, load_yaml
from .content import Post, load_posts, validate_posts
from .instagram import InstagramClient, InstagramError
from .links import story_link
from .scheduler import Slot, next_post, open_slot, tz, upcoming_slot
from .state import State

MAX_FAILURES_PER_POST = 3
# Historias de los reels: si la subida falla, se reintenta en las siguientes ejecuciones del publicador
# (cada 30 min) durante unas horas; pasado ese rato ya no tiene sentido (la historia dura 24 h).
MAX_STORY_FAILURES = 3
STORY_RETRY_HOURS = 6


@dataclass
class Outcome:
    status: str                 # published | dry-run | idle | skipped | error
    message: str
    post_id: str | None = None
    permalink: str | None = None


def media_urls(post: Post, base_url: str) -> dict:
    base = f"{base_url.rstrip('/')}/media/{post.id}"
    if post.formato == "reel":
        return {"video": f"{base}/reel.mp4", "cover": f"{base}/cover.jpg"}
    n = len(post.slides)
    return {"images": [f"{base}/{i:02d}.jpg" for i in range(1, n + 1)]}


def story_url(post: Post, base_url: str) -> str:
    """Vídeo de la versión para historias de un reel (lo genera build: el reel con el enlace corto escrito)."""
    return f"{base_url.rstrip('/')}/media/{post.id}/historia.mp4"


def check_urls(urls: dict, session: Any = None, timeout: int = 20) -> list[str]:
    """Comprueba que Instagram podrá descargar los archivos (deben ser públicos)."""
    session = session or requests.Session()
    missing = []
    flat = urls.get("images", []) + [u for k, u in urls.items() if k in ("video", "cover")]
    for u in flat:
        try:
            r = session.head(u, timeout=timeout, allow_redirects=True)
            if r.status_code >= 400:
                missing.append(f"{u} ({r.status_code})")
        except requests.RequestException as exc:
            missing.append(f"{u} ({exc.__class__.__name__})")
    return missing


def preflight(settings: Settings, need_credentials: bool = True, need_base_url: bool = True) -> list[str]:
    """Problemas que impiden publicar (vacío = todo listo)."""
    problems = []
    brand = settings.brand
    legal = brand.get("legal", {})
    if legal.get("exigir_clave_registro", True) and not brand.get("empresa", {}).get("clave_registro"):
        problems.append("Falta empresa.clave_registro en config/brand.yaml (obligatoria en la publicidad de una correduría).")
    if need_base_url and not settings.public_base_url:
        problems.append("Falta PUBLIC_BASE_URL: la URL pública donde está desplegada la carpeta dist/ (GitHub Pages o tu dominio).")
    if need_credentials:
        if not settings.get_env("IG_ACCESS_TOKEN"):
            problems.append("Falta el secreto IG_ACCESS_TOKEN.")
        # IG_USER_ID es opcional: el sistema lo saca del propio token (Instagram Login o Unified Login).
    return problems


def make_client(settings: Settings, resolve_user: bool = True) -> InstagramClient:
    from .tokenstore import current_token

    from .instagram import host_for_token

    ig = settings.brand.get("instagram", {})
    token = current_token(settings)
    client = InstagramClient(
        ig_user_id=settings.get_env("IG_USER_ID") or "",
        access_token=token,
        host=host_for_token(token, ig.get("api_host", "graph.instagram.com")),
        version=ig.get("api_version", "v25.0"),
        mark_ai=bool(ig.get("marcar_contenido_ia", False)),
    )
    if resolve_user and not client.ig_user_id:
        if client.host == "graph.instagram.com":
            # Instagram Login: el token ya dice de qué cuenta es.
            client.ig_user_id = str(client.me()["user_id"])
        else:
            # Unified Login / Facebook Login: se busca la cuenta de la marca entre las del token.
            client.ig_user_id = client.resolve_facebook_account(settings.brand.get("marca", {}).get("instagram_usuario"))
    return client


def _load(settings: Settings) -> tuple[list[Post], dict]:
    posts = load_posts(settings.content_file)
    hashtags = load_yaml(settings.hashtags_file)
    errors = validate_posts(posts, hashtags)
    if errors:
        raise ValueError("Hay errores en content/posts.yaml:\n  - " + "\n  - ".join(errors))
    return posts, hashtags


def music_query(post: Post, brand: dict) -> tuple[bool, str | None, bool]:
    """(activa, búsqueda, si vale la música en tendencia cuando la búsqueda no da nada) para un reel."""
    cfg = (brand.get("instagram") or {}).get("musica_reels") or {}
    propia = post.raw.get("musica")
    if not cfg.get("activa") or propia is False:
        return (False, None, False)
    query = str(propia).strip() if propia else (cfg.get("busquedas") or {}).get(post.producto) or cfg.get("busqueda")
    tendencias = post.producto not in (cfg.get("sin_tendencias") or [])
    return (True, query or None, tendencias)


# Canciones que no encajan con una correduría (cumpleaños, Navidad, fiesta, letras de amor…).
_MUSICA_DESCARTADA = re.compile(
    r"birthday|cumplea|christmas|navidad|xmas|holiday|santa|halloween|wedding|boda|love|amor|disco|party|fiesta|"
    r"la la|mariachi|bells|kids|baby|reggaet|trap|sexy|explicit|drunk|beer|vodka", re.I)


def music_ok(track: dict) -> bool:
    return not _MUSICA_DESCARTADA.search(f"{track.get('title') or ''} {track.get('display_artist') or ''}")


def pick_music(client, post: Post, brand: dict) -> tuple[str | None, str | None]:
    """Elige música autorizada de Instagram para un reel. Nunca falla: si algo va mal, el reel sale sin música."""
    activa, query, tendencias = music_query(post, brand)
    if not activa or not str(getattr(client, "host", "")).endswith("facebook.com"):
        return (None, None)
    fijas = [str(x) for x in (((brand.get("instagram") or {}).get("musica_reels") or {}).get("fijas") or {})
             .get(post.producto) or []] if not post.raw.get("musica") else []
    if fijas:
        elegida = fijas[int(hashlib.sha1(post.id.encode()).hexdigest(), 16) % len(fijas)]
        return (elegida, f"canción fija de {post.producto} ({elegida})")
    try:
        tracks = [t for t in (client.search_audio(query) if query else []) if music_ok(t)]
        if not tracks and tendencias:
            tracks = [t for t in client.search_audio(None) if music_ok(t)]
    except (InstagramError, requests.RequestException) as exc:
        print(f"Aviso: no se pudo buscar música ({exc}); el reel sale sin música.")
        return (None, None)
    if not tracks:
        return (None, None)
    # Elección estable por pieza entre las primeras opciones, para no repetir siempre la misma canción.
    track = tracks[int(hashlib.sha1(post.id.encode()).hexdigest(), 16) % min(len(tracks), 5)]
    nombre = " · ".join(x for x in (track.get("title"), track.get("display_artist")) if x)
    return (str(track["audio_id"]), nombre or str(track["audio_id"]))


def publish_post(settings: Settings, post: Post, hashtags: dict, *, client: InstagramClient | None = None,
                 dry_run: bool = False, http: Any = None, verify_urls: bool = True) -> tuple[str, str | None, str]:
    """Publica una pieza concreta. Devuelve (media_id, permalink, caption). La historia de los reels va
    aparte (publish_story_for), cuando el reel ya está apuntado en el registro."""
    from .comentarios import operativos

    caption = build_caption(post, settings.brand, hashtags, comentarios=operativos(settings))
    probs = caption_problems(caption)
    if probs:
        raise ValueError(f"[{post.id}] " + "; ".join(probs))
    urls = media_urls(post, settings.public_base_url)
    if verify_urls and not dry_run:
        missing = check_urls(urls, session=http)
        if missing:
            raise RuntimeError(
                "Instagram no podrá descargar estos archivos (¿está desplegada la web?):\n  - " + "\n  - ".join(missing)
            )
    if dry_run:
        return ("dry-run", None, caption)
    client = client or make_client(settings)
    if post.formato == "carrusel":
        res = client.publish_carousel(urls["images"], caption)
    elif post.formato == "imagen":
        res = client.publish_image(urls["images"][0], caption)
    elif post.formato == "reel":
        audio_id, musica = pick_music(client, post, settings.brand)
        if musica:
            print(f"Música del reel: {musica}")
        res = client.publish_reel(urls["video"], caption, urls.get("cover"), audio_id=audio_id)
        for aviso in getattr(client, "warnings", []):
            print(f"Aviso: {aviso}")
    elif post.formato == "historia":
        res = client.publish_story(urls["images"][0])
    else:  # pragma: no cover - validado antes
        raise ValueError(f"Formato desconocido: {post.formato}")
    return (res.media_id, res.permalink, caption)


def publish_story_for(settings: Settings, post: Post, state: State, *, client: InstagramClient,
                      now: datetime, http: Any = None) -> str | None:
    """Sube a historias la versión con enlace de un reel ya publicado y lo apunta en el registro.

    Nunca lanza (el reel ya está publicado y la historia no puede estropearlo): devuelve una línea para el
    registro de la ejecución, o None si la pieza no va a historias. Si falla, se apunta el fallo y la
    siguiente ejecución lo reintenta (pending_stories).
    """
    try:
        info = story_link(post, settings.brand)
    except ValueError as exc:
        return f"Aviso: historia no subida: {exc}"
    if not info:
        return None
    key = State.story_key(post.id)
    try:
        url = story_url(post, settings.public_base_url)
        missing = check_urls({"video": url}, session=http)
        if missing:
            raise RuntimeError("no está el vídeo de la historia en la web: " + ", ".join(missing))
        res = client.publish_story_video(url)
    except Exception as exc:  # noqa: BLE001 - cualquier fallo de la historia se apunta y se reintenta
        state.record_failure(key, None, f"{exc.__class__.__name__}: {exc}", now)
        quedan = MAX_STORY_FAILURES - state.recent_failures(key)
        return (f"Aviso: la historia de «{post.id}» no se pudo subir ({exc}); "
                + ("se reintenta en la próxima ejecución." if quedan > 0 else "no se reintenta más."))
    state.record_story(post.id, res.media_id, info["texto"], now)
    return f"Historia con el enlace {info['texto']} subida ({res.media_id})."


def pending_stories(settings: Settings, state: State, posts: list[Post], now: datetime) -> list[Post]:
    """Reels publicados hace menos de STORY_RETRY_HOURS cuya historia aún no se ha subido (y no ha fallado
    ya MAX_STORY_FAILURES veces)."""
    by_id = {p.id: p for p in posts}
    out: list[Post] = []
    for post_id in dict.fromkeys(r.get("post_id") for r in state.published):
        post, rec = by_id.get(post_id), state.last_record(post_id)
        if post is None or rec is None or rec.get("historia") or rec.get("formato") != "reel":
            continue
        if not _within(rec.get("published_at"), now, STORY_RETRY_HOURS):
            continue
        if state.recent_failures(State.story_key(post_id)) >= MAX_STORY_FAILURES:
            continue
        try:
            if story_link(post, settings.brand) is None:
                continue
        except ValueError:
            continue
        out.append(post)
    return out


def _within(iso: Any, now: datetime, hours: float) -> bool:
    """¿La fecha ISO del registro («published_at») es de las últimas `hours` horas?"""
    try:
        return timedelta(0) <= now - datetime.fromisoformat(str(iso)) <= timedelta(hours=hours)
    except (ValueError, TypeError):
        return False


def retry_stories(settings: Settings, now: datetime, *, client: InstagramClient | None = None,
                  http: Any = None, skip: set[str] = frozenset()) -> list[str]:
    """Reintenta las historias pendientes (ver pending_stories). Devuelve líneas para el registro."""
    state = State.load(settings.state_file)
    recientes = [r for r in state.published if r.get("formato") == "reel" and not r.get("historia")
                 and r.get("post_id") not in skip and _within(r.get("published_at"), now, STORY_RETRY_HOURS)]
    if not recientes:
        return []   # lo normal: nada pendiente (ni se leen las piezas ni se llama a Instagram)
    try:
        posts, _ = _load(settings)
    except ValueError as exc:
        return [f"Aviso: no se pudieron reintentar las historias pendientes ({exc})."]
    pending = [p for p in pending_stories(settings, state, posts, now) if p.id not in skip]
    if not pending or preflight(settings):
        return []
    lines = []
    try:
        client = client or make_client(settings)
    except (InstagramError, requests.RequestException, KeyError, ValueError) as exc:
        return [f"Aviso: no se pudieron reintentar las historias pendientes ({exc})."]
    for post in pending:
        line = publish_story_for(settings, post, state, client=client, now=now, http=http)
        if line:
            lines.append(f"[{post.id}] {line}")
    state.save()
    return lines


def wait_for_slot(settings: Settings, now: datetime | None = None, max_minutes: int = 140) -> tuple[float, Slot] | None:
    """Segundos que faltan para la próxima franja, si empieza dentro de `max_minutes` y aún no está cubierta.

    GitHub no lanza el cron con puntualidad (a veces pasa dos horas sin lanzarlo). El publicador que llega
    antes de la hora espera dormido hasta la franja y así la pieza sale a su hora exacta.
    """
    schedule = settings.schedule
    now = (now or datetime.now(tz(schedule))).astimezone(tz(schedule))
    if open_slot(now, schedule) is not None:
        return None
    slot = upcoming_slot(now, schedule, max_minutes)
    if slot is None or State.load(settings.state_file).slot_done(slot.key):
        return None
    return ((slot.start - now).total_seconds(), slot)


def publish_due(settings: Settings, now: datetime | None = None, *, dry_run: bool = False,
                client: InstagramClient | None = None, http: Any = None) -> Outcome:
    schedule = settings.schedule
    now = (now or datetime.now(tz(schedule))).astimezone(tz(schedule))
    outcome = _publish_slot(settings, now, dry_run=dry_run, client=client, http=http)
    if not dry_run:
        # Historias de reels que fallaron en una ejecución anterior (la del reel de ahora ya se intentó).
        hecho = {outcome.post_id} if outcome.post_id else set()
        extra = retry_stories(settings, now, client=client, http=http, skip=hecho)
        if extra:
            outcome.message += "\n" + "\n".join(extra)
    return outcome


def _publish_slot(settings: Settings, now: datetime, *, dry_run: bool, client: InstagramClient | None,
                  http: Any) -> Outcome:
    schedule = settings.schedule
    slot: Slot | None = open_slot(now, schedule)
    if slot is None:
        return Outcome("idle", f"{now:%Y-%m-%d %H:%M}: no hay ninguna franja abierta ahora.")
    state = State.load(settings.state_file)
    if state.slot_done(slot.key):
        return Outcome("idle", f"La franja {slot.key} ya está cubierta.")
    posts, hashtags = _load(settings)
    done = state.published_ids()
    # Saltamos piezas que han fallado demasiadas veces (quedan en state para revisarlas)
    blocked = {p.id for p in posts if state.recent_failures(p.id) >= MAX_FAILURES_PER_POST}
    post = next_post(posts, done | blocked, slot.start.date(), slot.formats)
    if post is None:
        return Outcome("idle", "La cola está vacía o no hay piezas permitidas para hoy. Añade publicaciones en content/posts.yaml.")
    problems = preflight(settings, need_credentials=not dry_run, need_base_url=not dry_run)
    if problems:
        return Outcome("error", "No se puede publicar:\n  - " + "\n  - ".join(problems), post.id)
    try:
        if not dry_run:
            client = client or make_client(settings)
        media_id, permalink, caption = publish_post(settings, post, hashtags, client=client, dry_run=dry_run, http=http)
    except (InstagramError, RuntimeError, ValueError, requests.RequestException) as exc:
        if not dry_run:
            state.record_failure(post.id, slot.key, str(exc), now)
            state.save()
        return Outcome("error", f"Error publicando {post.id}: {exc}", post.id)
    if dry_run:
        return Outcome("dry-run", f"[simulación] En la franja {slot.key} se publicaría «{post.id}»"
                       f"{_story_note(settings, post)}:\n\n{caption}", post.id)
    state.record(post.id, slot.key, media_id, permalink, post.formato, now)
    state.save()
    msg = f"Publicado «{post.id}» en la franja {slot.key}: {permalink or media_id}"
    historia = publish_story_for(settings, post, state, client=client, now=now, http=http)
    if historia:
        state.save()
        msg += f"\n{historia}"
    return Outcome("published", msg, post.id, permalink)


def _story_note(settings: Settings, post: Post) -> str:
    """Para las simulaciones: « y la subiría a historias con el enlace …»."""
    try:
        info = story_link(post, settings.brand)
    except ValueError as exc:
        return f" (la historia fallaría: {exc})"
    return f" y la subiría a historias con el enlace {info['texto']}" if info else ""


def publish_now(settings: Settings, post_id: str, *, dry_run: bool = False, force: bool = False,
                client: InstagramClient | None = None, http: Any = None) -> Outcome:
    """Publica una pieza concreta ahora mismo (fuera de franja)."""
    posts, hashtags = _load(settings)
    post = next((p for p in posts if p.id == post_id), None)
    if post is None:
        return Outcome("error", f"No existe la pieza «{post_id}» en content/posts.yaml")
    state = State.load(settings.state_file)
    if state.is_published(post_id) and not force:
        return Outcome("skipped", f"«{post_id}» ya se publicó. Usa --force si quieres repetirla.", post_id)
    problems = preflight(settings, need_credentials=not dry_run, need_base_url=not dry_run)
    if problems:
        return Outcome("error", "No se puede publicar:\n  - " + "\n  - ".join(problems), post_id)
    now = datetime.now(tz(settings.schedule))
    try:
        if not dry_run:
            client = client or make_client(settings)
        media_id, permalink, caption = publish_post(settings, post, hashtags, client=client, dry_run=dry_run, http=http)
    except (InstagramError, RuntimeError, ValueError, requests.RequestException) as exc:
        if not dry_run:
            state.record_failure(post_id, None, str(exc), now)
            state.save()
        return Outcome("error", f"Error publicando {post_id}: {exc}", post_id)
    if dry_run:
        return Outcome("dry-run", f"[simulación] Se publicaría «{post_id}»{_story_note(settings, post)}:\n\n{caption}",
                       post_id)
    state.record(post_id, f"manual-{now:%Y-%m-%dT%H:%M}", media_id, permalink, post.formato, now)
    state.save()
    msg = f"Publicado «{post_id}»: {permalink or media_id}"
    historia = publish_story_for(settings, post, state, client=client, now=now, http=http)
    if historia:
        state.save()
        msg += f"\n{historia}"
    return Outcome("published", msg, post_id, permalink)
