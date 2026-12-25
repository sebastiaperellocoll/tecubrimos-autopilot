"""Línea de comandos de Te Cubrimos Autopilot.

Ejemplos:
  python -m tecubrimos check                       # valida configuración y contenidos
  python -m tecubrimos build                       # genera dist/ (web + imágenes + reels)
  python -m tecubrimos clips                       # descarga los vídeos de fondo de los reels
  python -m tecubrimos preview                     # cuadrícula del perfil + calendario
  python -m tecubrimos caption hipoteca-seguro-banco
  python -m tecubrimos publish-due --dry-run       # simula la publicación de la franja actual
  python -m tecubrimos publish-due                 # publica si hay franja abierta
  python -m tecubrimos publish hola-somos-tecubrimos  # publica una pieza concreta ya
  python -m tecubrimos refresh-token           # renueva el token y lo guarda cifrado en state/
  python -m tecubrimos ai-drafts --n 8             # propone piezas nuevas con Claude
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from .captions import build_caption, caption_problems
from .config import load_settings, load_yaml
from .content import load_posts, validate_posts
from .felicitaciones import todas as todas_las_piezas
from .links import bio_link, portal_url
from .publisher import preflight, publish_due, publish_now, wait_for_slot
from .scheduler import tz
from .state import State


def _settings(args):
    return load_settings(Path(args.root) if args.root else None)


def cmd_check(args) -> int:
    s = _settings(args)
    from .clips import load_clips, validate_clips

    from . import felicitaciones

    posts = todas_las_piezas(s.content_file)
    hashtags = load_yaml(s.hashtags_file)
    catalog = load_clips(s)
    errors = validate_posts(posts, hashtags, clips=catalog) + validate_clips(catalog)
    errors += felicitaciones.validar(felicitaciones.cargar(felicitaciones.archivo(s.content_file)))
    fiestas = [p for p in posts if p.es_felicitacion and p.fecha_fija >= felicitaciones.hoy_madrid()]
    for p in posts:
        cap = build_caption(p, s.brand, hashtags, comentarios=True)   # la versión más larga
        errors += [f"[{p.id}] {e}" for e in caption_problems(cap)]
    for key in ("salud", "vida", "decesos", "cita", "general"):
        try:
            portal_url(s.brand, key)
        except ValueError as exc:
            errors.append(str(exc))
    from .articles import load_articles, published, validate_articles
    from .build import articles_dir

    from .articles import today_madrid
    from .build import form_settings, herramientas_dir, otras_paginas, paginas_dir, productos_dir
    from .productos import PAGINAS_FIJAS, load_paginas, load_productos, validate_paginas, validate_productos

    articulos = load_articles(articles_dir(s))
    errors += [f"[noticias] {e}" for e in validate_articles(articulos)]
    productos = load_productos(productos_dir(s))
    paginas = load_paginas(paginas_dir(s))
    herramientas = load_paginas(herramientas_dir(s))
    errors += [f"[productos] {e}" for e in validate_productos(productos, articulos, today_madrid(),
                                                              otras_paginas=otras_paginas(s))]
    validos = {pr.slug for pr in productos} | {pg.slug for pg in paginas + herramientas} | PAGINAS_FIJAS
    errors += [f"[páginas] {e}" for e in validate_paginas(paginas, validos)]
    errors += [f"[herramientas] {e}" for e in validate_paginas(herramientas, validos)]
    from .build import enlaces_cortos_web, legal_dir
    from .links import short_link_text, story_link

    enlaces = {}
    try:
        enlaces = enlaces_cortos_web(s.brand, validos | {lg.slug for lg in load_paginas(legal_dir(s))})
    except ValueError as exc:
        errors.append(str(exc))
    historias = 0
    for p in posts:
        try:
            historias += story_link(p, s.brand) is not None
        except ValueError as exc:
            errors.append(str(exc))
    try:
        form = form_settings(s.brand)
    except ValueError as exc:
        errors.append(str(exc))
        form = {}
    warn = preflight(s, need_credentials=False)
    print(f"Publicaciones en cola: {len(posts) - len([p for p in posts if p.es_felicitacion])}")
    print("Próximas felicitaciones: " + (", ".join(
        f"{p.raw['felicitacion']} ({p.fecha_fija:%d/%m/%Y} {p.hora_fija})" for p in fiestas) or "ninguna"))
    ya = published(articulos)
    print(f"Noticias de la web: {len(ya)} publicadas, {len(articulos) - len(ya)} programadas")
    print(f"Páginas de producto: {', '.join('/' + p.url_path for p in productos) or 'ninguna'}")
    destino = form.get("endpoint") or (f"WhatsApp {form['whatsapp']}" if form.get("whatsapp") else
                                       f"correo del visitante → {form.get('email')}")
    print(f"Formulario «Pide tu precio»: {destino}")
    if enlaces:
        print("Enlaces cortos: " + ", ".join(short_link_text(s.brand, r) for r in enlaces))
    print(f"Piezas que también salen en historias: {historias}")
    state = State.load(s.state_file)
    print(f"Ya publicadas: {len(state.published_ids())}")
    print(f"Enlace para la bio de Instagram: {bio_link(s.brand)}")
    if warn:
        print("\nAvisos antes de publicar:")
        for w in warn:
            print(f"  ⚠ {w}")
    if errors:
        print("\nErrores:")
        for e in errors:
            print(f"  ✗ {e}")
        return 1
    print("\n✓ Contenido y configuración correctos.")
    return 0


def cmd_build(args) -> int:
    from .build import build_media, build_site, render_og

    s = _settings(args)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print("Generando web de enlace…")
    build_site(s, out)
    if not args.skip_og:
        render_og(s, out)
    if not args.site_only:
        print("Generando piezas…")
        res = build_media(s, out, only=args.only, limit=args.limit, make_video=not args.no_video,
                          cache_dir=Path(args.cache) if args.cache else None)
        print(f"✓ {res['posts']} piezas en {out / 'media'}")
        for n in res.get("notes") or []:
            print(f"  · {n}")
        for w in res["warnings"]:
            print(f"  ⚠ {w}")
        if res["warnings"] and args.strict:
            return 1
    print(f"✓ Web en {out / 'index.html'}")
    return 0


def cmd_clips(args) -> int:
    """Descarga los vídeos de stock que usan los reels (y opcionalmente un muestrario para elegir)."""
    from .clips import clips_dir, contact_sheet, download_clips, load_clips, used_clip_ids, validate_clips

    s = _settings(args)
    catalog = load_clips(s)
    errors = validate_clips(catalog)
    for e in errors:
        print(f"  ✗ {e}")
    if args.ids:
        ids = args.ids
    elif args.todos:
        ids = list(catalog)
    else:
        ids = used_clip_ids(todas_las_piezas(s.content_file))
    if not ids:
        print("Ningún reel usa vídeos de fondo todavía.")
        return 1 if errors else 0
    print(f"Vídeos de fondo ({len(ids)}) → {clips_dir(s)}")
    res = download_clips(s, ids)
    for cid, msg in res["ok"]:
        print(f"  ✓ {cid}: {msg}")
    for cid, msg in res["failed"]:
        print(f"  ⚠ {cid}: {msg} (esas diapositivas saldrán con el fondo de marca)")
    if args.muestrario:
        sheet = contact_sheet(s, Path(args.muestrario), ids)
        print(f"✓ Muestrario: {sheet}" if sheet else "  (no hay clips descargados para el muestrario)")
    if errors or (args.estricto and res["failed"]):
        return 1
    return 0


def cmd_preview(args) -> int:
    from .preview import calendar_rows, grid_preview, write_calendar

    s = _settings(args)
    posts = todas_las_piezas(s.content_file)
    state = State.load(s.state_file)
    start = date.fromisoformat(args.start) if args.start else datetime.now(tz(s.schedule)).date()
    rows = calendar_rows(posts, state.published_ids(), start, s.schedule, days=args.days)
    out_dir = Path(args.out)
    write_calendar(rows, out_dir / "calendario.csv")
    order = {r["id"]: i for i, r in enumerate(rows)}
    ordered = sorted([p for p in posts if p.id in order], key=lambda p: order[p.id])
    media = Path(args.media)
    if media.exists():
        grid_preview(media, ordered, out_dir / "perfil-preview.jpg", rows=args.rows)
        print(f"✓ Vista previa del perfil: {out_dir / 'perfil-preview.jpg'}")
    print(f"✓ Calendario ({len(rows)} publicaciones): {out_dir / 'calendario.csv'}")
    for r in rows[: args.show]:
        print(f"  {r['fecha']} {r['dia'][:3]} {r['hora']}  {r['formato']:<8} {r['producto']:<8} {r['id']}")
    return 0


def cmd_caption(args) -> int:
    s = _settings(args)
    posts = {p.id: p for p in todas_las_piezas(s.content_file)}
    if args.post_id not in posts:
        print(f"No existe «{args.post_id}»", file=sys.stderr)
        return 1
    from .comentarios import operativos

    cap = build_caption(posts[args.post_id], s.brand, load_yaml(s.hashtags_file), comentarios=operativos(s))
    print(cap)
    print(f"\n— {len(cap)} caracteres")
    return 0


def _print_outcome(o) -> int:
    print(o.message)
    if o.status == "error":
        return 1
    return 0


def cmd_publish_due(args) -> int:
    s = _settings(args)
    now = datetime.fromisoformat(args.now).replace(tzinfo=tz(s.schedule)) if args.now else None
    return _print_outcome(publish_due(s, now=now, dry_run=args.dry_run))


def cmd_esperar_franja(args) -> int:
    import time

    s = _settings(args)
    res = wait_for_slot(s, max_minutes=args.max_minutos)
    if res is None:
        print("No hay ninguna franja pendiente que empiece pronto: no hace falta esperar.")
        return 0
    seconds, slot = res
    print(f"La franja {slot.key} empieza dentro de {seconds / 60:.0f} minutos: espero para publicar a su hora.",
          flush=True)
    time.sleep(max(0.0, seconds) + 5)
    return 0


def cmd_publish(args) -> int:
    s = _settings(args)
    return _print_outcome(publish_now(s, args.post_id, dry_run=args.dry_run, force=args.force))


def cmd_refresh_token(args) -> int:
    from . import tokenstore
    from .instagram import InstagramError, refresh_instagram_token

    s = _settings(args)
    secret = s.get_env("IG_ACCESS_TOKEN")
    if not secret:
        print("Falta el secreto IG_ACCESS_TOKEN", file=sys.stderr)
        return 1
    from .instagram import is_system_token

    if is_system_token(secret):
        print("El token es de usuario del sistema de Meta (Unified Login): no caduca y no hace falta renovarlo.")
        return 0
    try:
        data = refresh_instagram_token(tokenstore.current_token(s))
    except InstagramError as exc:
        # Instagram solo renueva tokens con más de 24 h: si es nuevo, se renovará en la próxima pasada.
        print(f"⚠ No se ha renovado esta vez: {exc}")
        return 0 if args.tolerante else 1
    tokenstore.save(s.root, secret, data["access_token"], data.get("expires_in"))
    days = int(data.get("expires_in", 0)) // 86400
    print(f"✓ Token renovado: válido ~{days} días. Guardado cifrado en {tokenstore.TOKEN_FILE}.")
    return 0


def cmd_musica(args) -> int:
    """Muestra la música que se pondría a los reels (solo lectura: no publica nada)."""
    from .instagram import InstagramError
    from .publisher import make_client, music_ok, music_query

    s = _settings(args)
    client = make_client(s)
    if not client.host.endswith("facebook.com"):
        print("La música para reels solo está disponible con un token de graph.facebook.com («EAA…»).")
        return 0
    from .content import Post

    if args.buscar:   # una o varias búsquedas separadas por comas
        tareas = [(f"«{q.strip()}»", q.strip(), False) for q in args.buscar.split(",") if q.strip()]
    else:
        tareas = []
        for producto in ([args.producto] if args.producto else ["salud", "vida", "decesos", "baja", "marca"]):
            _, query, tendencias = music_query(Post(id="prueba", titulo="", producto=producto, formato="reel",
                                                    slides=[], gancho="", cuerpo=""), s.brand)
            tareas.append((producto, query, tendencias))
    for producto, query, tendencias in tareas:
        try:
            tracks = client.search_audio(query) if query else []
            origen = f"búsqueda «{query}»"
            if not tracks and tendencias:
                tracks, origen = client.search_audio(None), "en tendencia"
        except InstagramError as exc:
            print(f"✗ {producto}: la API de audio respondió con un error: {exc}")
            return 1
        validas = [t for t in tracks if music_ok(t)]
        print(f"{producto} ({origen}): {len(tracks)} canciones, {len(validas)} válidas para la marca")
        for t in validas[:args.n]:
            dur = int(t.get("duration_in_ms") or 0) // 1000
            print(f"  · {t.get('title')} — {t.get('display_artist') or t.get('ig_username') or ''} ({dur} s) · id {t.get('audio_id')}")
    return 0


def _cuenta_comentarios(s, client) -> None:
    """Permisos para «comenta PRECIO → enlace por mensaje» y cómo va."""
    from .comentarios import PERMISOS, EstadoComentarios, estado_path
    from .instagram import InstagramError

    try:
        permisos = client.permissions()
    except InstagramError as exc:
        permisos = None
        print(f"  No se pudieron consultar los permisos del token: {exc}")
    if permisos is not None:
        print("  Permisos del token: " + ", ".join(sorted(permisos)))
        faltan = [p for p in PERMISOS if p not in permisos]
        if faltan:
            print("  ✗ Contestar comentarios con el enlace por mensaje: faltan " + ", ".join(faltan)
                  + ". Genera un token nuevo con esos permisos y pégalo en IG_ACCESS_TOKEN.")
        else:
            print("  ✓ El token puede leer comentarios y contestar por mensaje.")
    est = EstadoComentarios.load(estado_path(s))
    estado = ("funciona: ya ha salido algún mensaje" if est.operativo and est.envio == "ok"
              else "listo, aún no ha salido ningún mensaje" if est.operativo
              else "aún no comprobado" if est.comprobado is None else "no funciona")
    print(f"  Comenta PRECIO → enlace por mensaje: {estado}" + (f" ({est.aviso})" if est.aviso else ""))


def cmd_comentarios(args) -> int:
    """Contesta por mensaje, con el enlace del tarificador, a quien comenta la palabra clave."""
    from .comentarios import responder

    s = _settings(args)
    for line in responder(s, datetime.now(tz(s.schedule))):
        print(line)
    return 0


def cmd_cuenta(args) -> int:
    """Comprueba el token y muestra el IG_USER_ID y el uso del límite de publicación."""
    from .instagram import InstagramError
    from .publisher import make_client

    from . import tokenstore

    s = _settings(args)
    try:
        client = make_client(s)
        info = client.whoami()
        print(f"✓ Token válido para @{info.get('username')} (id {info.get('id')}) · {client.host}")
        from .instagram import is_system_token
        if is_system_token(client.token):
            print("  Token de usuario del sistema (Unified Login): no caduca.")
        fechas = tokenstore.info(s.root)
        if fechas.get("caduca"):
            print(f"  Última renovación automática: {fechas['renovado']} · caduca: {fechas['caduca']}")
        lim = client.publishing_limit()
        for item in lim.get("data", []):
            used = item.get("quota_usage")
            total = (item.get("config") or {}).get("quota_total")
            print(f"  Publicaciones por API en las últimas 24 h: {used} de {total}")
        _cuenta_comentarios(s, client)
    except InstagramError as exc:
        print(f"✗ {exc}")
        if exc.code == 190:
            print(f"  {tokenstore.describe_token(s.get_env('IG_ACCESS_TOKEN'))}")
        return 1
    return 0


def cmd_probar_meta(args) -> int:
    """Comprueba que Meta descarga las piezas desde la web: crea un contenedor de prueba sin publicarlo."""
    from datetime import date

    from .instagram import InstagramError
    from .publisher import _load, make_client, media_urls
    from .scheduler import next_post
    from .state import State

    s = _settings(args)
    posts, _ = _load(s)
    if args.pieza:
        post = next((p for p in posts if p.id == args.pieza), None)
    else:
        post = next_post(posts, State.load(s.state_file).published_ids(), date.today(), None)
    if post is None:
        print("✗ No hay ninguna pieza que probar.")
        return 1
    urls = media_urls(post, s.public_base_url)
    url = (urls.get("images") or [urls.get("cover")])[0]
    try:
        client = make_client(s)
        cid = client.create_image(url, carousel_item=True)
        client.wait_ready(cid, timeout=180, interval=3)
    except InstagramError as exc:
        print(f"✗ Meta no pudo preparar {url}: {exc}")
        return 1
    print(f"✓ Meta descarga bien las piezas desde la web: {url}")
    print(f"  Contenedor de prueba {cid}: no se publica y Meta lo descarta solo.")
    # Historias: el vídeo con enlace del próximo reel, preparado como historia sin publicarlo.
    from .links import story_link
    from .publisher import story_url

    hechas = State.load(s.state_file).published_ids()
    reel = post if post.formato == "reel" else next_post(posts, hechas, date.today(), ("reel",))
    try:
        info = story_link(reel, s.brand) if reel else None
    except ValueError as exc:
        print(f"✗ {exc}")
        return 1
    if info:
        surl = story_url(reel, s.public_base_url)
        try:
            sid = client.create_story_video(surl)
            client.wait_ready(sid, timeout=600, interval=10)
        except InstagramError as exc:
            print(f"✗ Meta no pudo preparar la historia {surl}: {exc}")
            print("  (Instagram solo deja publicar historias por la API a las cuentas de tipo Empresa.)")
            return 1
        print(f"✓ Historias: Meta prepara bien {surl} (enlace {info['texto']}).")
        print(f"  Contenedor de prueba {sid}: no se publica y Meta lo descarta solo.")
    return 0


def cmd_ai_drafts(args) -> int:
    from .ai_writer import append_to_queue, generate_drafts

    s = _settings(args)
    good, errors = generate_drafts(s, n=args.n, model=args.model)
    for e in errors:
        print(f"  descartada → {e}")
    if args.dry_run:
        import yaml

        print(yaml.safe_dump(good, allow_unicode=True, sort_keys=False))
        return 0
    added = append_to_queue(s, good)
    print(f"✓ {added} piezas nuevas añadidas al final de content/posts.yaml")
    return 0 if added else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tecubrimos", description="Te Cubrimos Autopilot: contenidos y publicación en Instagram")
    ap.add_argument("--root", help="carpeta del proyecto (por defecto, la del repositorio)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="valida configuración y contenidos")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("build", help="genera dist/: web de enlace + imágenes + reels")
    p.add_argument("--out", default="dist")
    p.add_argument("--only", nargs="*", help="solo estas piezas (ids)")
    p.add_argument("--limit", type=int)
    p.add_argument("--no-video", action="store_true", help="no generar los MP4 de los reels")
    p.add_argument("--site-only", action="store_true", help="solo la web, sin piezas")
    p.add_argument("--skip-og", action="store_true")
    p.add_argument("--cache", help="carpeta de caché para no volver a renderizar lo que no cambia")
    p.add_argument("--strict", action="store_true", help="falla si algún texto no cabe")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("clips", help="descarga los vídeos de stock de los reels (content/clips.yaml)")
    p.add_argument("ids", nargs="*", help="solo estos clips (por defecto, los que usan los reels)")
    p.add_argument("--todos", action="store_true", help="todo el catálogo, se use o no")
    p.add_argument("--muestrario", help="guarda una hoja con un fotograma de cada clip (JPEG)")
    p.add_argument("--estricto", action="store_true", help="falla si alguno no se puede descargar")
    p.set_defaults(func=cmd_clips)

    p = sub.add_parser("preview", help="cuadrícula del perfil y calendario proyectado")
    p.add_argument("--start", help="fecha de inicio AAAA-MM-DD (por defecto, hoy)")
    p.add_argument("--days", type=int, default=120)
    p.add_argument("--rows", type=int, default=4)
    p.add_argument("--show", type=int, default=20)
    p.add_argument("--media", default="dist/media")
    p.add_argument("--out", default="build")
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("caption", help="muestra el texto de una pieza")
    p.add_argument("post_id")
    p.set_defaults(func=cmd_caption)

    p = sub.add_parser("publish-due", help="publica la pieza de la franja abierta (si la hay)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--now", help="simular otra hora: AAAA-MM-DDTHH:MM (hora de Mallorca)")
    p.set_defaults(func=cmd_publish_due)

    p = sub.add_parser("musica", help="muestra la música que se pondría a los reels (solo lectura)")
    p.add_argument("--producto", choices=["salud", "vida", "decesos", "baja", "marca"])
    p.add_argument("--buscar", help="busca otra palabra en lugar de la configurada")
    p.add_argument("--n", type=int, default=8, help="cuántas canciones mostrar")
    p.set_defaults(func=cmd_musica)

    p = sub.add_parser("esperar-franja", help="si la próxima franja empieza pronto, espera a su hora exacta")
    p.add_argument("--max-minutos", type=int, default=140)
    p.set_defaults(func=cmd_esperar_franja)

    p = sub.add_parser("publish", help="publica una pieza concreta ahora")
    p.add_argument("post_id")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="publicar aunque ya se hubiera publicado")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("refresh-token", help="renueva el token de Instagram y lo guarda cifrado en state/")
    p.add_argument("--tolerante", action="store_true", help="no fallar si Instagram aún no deja renovarlo (token < 24 h)")
    p.set_defaults(func=cmd_refresh_token)

    p = sub.add_parser("cuenta", help="comprueba el token, muestra tu IG_USER_ID y el límite de publicación")
    p.set_defaults(func=cmd_cuenta)

    p = sub.add_parser("comentarios", help="manda por mensaje el enlace del tarificador a quien comenta PRECIO")
    p.set_defaults(func=cmd_comentarios)

    p = sub.add_parser("probar-meta", help="comprueba que Meta descarga las piezas de la web (sin publicar nada)")
    p.add_argument("pieza", nargs="?", default=None, help="id de la pieza (por defecto, la siguiente de la cola)")
    p.set_defaults(func=cmd_probar_meta)

    p = sub.add_parser("ai-drafts", help="propone piezas nuevas con Claude (requiere ANTHROPIC_API_KEY)")
    p.add_argument("--n", type=int, default=8)
    p.add_argument("--model")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_ai_drafts)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
