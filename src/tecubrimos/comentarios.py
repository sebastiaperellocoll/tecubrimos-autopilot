"""Comenta PRECIO → enlace por mensaje directo.

Instagram no deja que los enlaces de las publicaciones y los reels se puedan tocar (solo pagando Meta One,
y desde la app). En los mensajes directos, sí. Por eso, cuando alguien comenta la palabra clave en una
publicación reciente, el sistema le manda por mensaje el enlace directo al tarificador del producto de esa
publicación (respuesta privada de la API de Instagram: un mensaje por comentario, en los 7 días siguientes)
y contesta al comentario en público para que los demás vean que funciona.

Lo que ya se ha atendido queda en state/comentarios.json, que se guarda en el repositorio como el registro
de publicaciones. La llamada «Comenta PRECIO…» solo sale en los textos cuando esto funciona (operativo).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .config import Settings
from .felicitaciones import todas as todas_las_piezas
from .instagram import InstagramClient, InstagramError
from .links import enlace_directo
from .state import State

# Permisos que necesita el token (Facebook Login / inicio de sesión unificado) para leer los comentarios
# y contestar por mensaje.
PERMISOS = ("instagram_manage_comments", "instagram_manage_messages")
# Errores de Instagram que quieren decir «esta app no puede hacerlo» (no un fallo de un comentario).
CODIGOS_SIN_PERMISO = {3, 10, 200, 230, 298, 299}
MAX_FALLOS = 3
GUARDAR_DIAS = 30


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes: «PRÉCIO», «Precio» y «precio» son lo mismo."""
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def pide_enlace(texto: str, palabras: list[str]) -> bool:
    """¿El comentario lleva alguna de las palabras clave (como palabra suelta)?"""
    t = normalizar(texto)
    return any(re.search(rf"(?<![a-z0-9]){re.escape(normalizar(p))}(?![a-z0-9])", t) for p in palabras if p)


def sin_permiso(exc: InstagramError) -> bool:
    msg = str(exc).lower()
    return exc.code in CODIGOS_SIN_PERMISO or "permission" in msg or "permiso" in msg


@dataclass
class EstadoComentarios:
    path: Path
    atendidos: dict[str, dict] = field(default_factory=dict)   # id del comentario → qué se hizo
    fallos: dict[str, int] = field(default_factory=dict)        # id del comentario → intentos fallidos
    permisos: bool | None = None     # el token tiene los permisos (None: no se pueden consultar)
    lectura: bool | None = None      # se pudieron leer los comentarios en la última revisión
    envio: str | None = None         # «ok» si ya salió algún mensaje; «bloqueado: …» si Instagram no deja
    aviso: str | None = None
    comprobado: str | None = None

    @property
    def operativo(self) -> bool:
        """¿Se puede invitar a comentar? Se leen los comentarios, Instagram deja mandar mensajes y los
        permisos están (o, si no se pueden consultar, ya ha salido algún mensaje)."""
        bloqueado = str(self.envio or "").startswith("bloqueado")
        return (self.lectura is True and not bloqueado and self.permisos is not False
                and (self.permisos is True or self.envio == "ok"))

    @classmethod
    def load(cls, path: Path) -> "EstadoComentarios":
        if not path.exists():
            return cls(path)
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
        return cls(path, dict(data.get("atendidos") or {}), {k: int(v) for k, v in (data.get("fallos") or {}).items()},
                   data.get("permisos"), data.get("lectura"), data.get("envio"), data.get("aviso"),
                   data.get("comprobado"))

    def save(self, now: datetime) -> None:
        limite = (now - timedelta(days=GUARDAR_DIAS)).isoformat(timespec="seconds")
        self.atendidos = {k: v for k, v in self.atendidos.items() if str(v.get("at") or "") >= limite}
        self.fallos = {k: v for k, v in self.fallos.items() if k not in self.atendidos}
        data = {"operativo": self.operativo, "permisos": self.permisos, "lectura": self.lectura, "envio": self.envio,
                "aviso": self.aviso, "comprobado": self.comprobado, "atendidos": self.atendidos, "fallos": self.fallos}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def estado_path(settings: Settings) -> Path:
    return settings.state_file.parent / "comentarios.json"


def operativos(settings: Settings) -> bool:
    """¿Se puede invitar a comentar la palabra clave? Activo en config y comprobado que funciona."""
    cfg = settings.brand.get("comentarios") or {}
    return bool(cfg.get("activa")) and EstadoComentarios.load(estado_path(settings)).operativo


def mensaje_para(post, brand: dict) -> str:
    cfg = brand.get("comentarios") or {}
    enlace = (enlace_directo(post, brand, "mensaje") if post else None) or str(brand.get("marca", {}).get("web") or "")
    acciones = cfg.get("acciones") or {}
    from .links import ruta_enlace

    accion = acciones.get(ruta_enlace(post, brand) if post else "") or acciones.get("general") or "calcular tu precio"
    return str(cfg.get("mensaje") or "{enlace}").replace("{accion}", accion).replace("{enlace}", enlace).strip()


def _fecha(valor: Any) -> datetime | None:
    try:  # Instagram da «2026-12-22T19:45:12+0000»
        return datetime.strptime(str(valor), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        try:
            return datetime.fromisoformat(str(valor))
        except ValueError:
            return None


def responder(settings: Settings, now: datetime, *, client: InstagramClient | None = None) -> list[str]:
    """Atiende los comentarios nuevos de las publicaciones de los últimos días. Devuelve líneas para el
    registro de la ejecución. No lanza por un comentario: los fallos se apuntan y se reintentan."""
    cfg = settings.brand.get("comentarios") or {}
    if not cfg.get("activa"):
        return []
    dias = int(cfg.get("dias") or 7)
    palabras = [str(p) for p in (cfg.get("palabras") or ["precio"])]
    est = EstadoComentarios.load(estado_path(settings))
    state = State.load(settings.state_file)
    desde = now - timedelta(days=dias)
    recientes = []
    for rec in state.published:
        when = _fecha(rec.get("published_at"))
        if rec.get("media_id") and rec.get("formato") != "historia" and when and when >= desde:
            recientes.append(rec)
    if not recientes:
        return []
    posts = {p.id: p for p in todas_las_piezas(settings.content_file, now.date())}
    if client is None:
        from .publisher import make_client

        client = make_client(settings)
    lines: list[str] = []
    est.comprobado = now.isoformat(timespec="seconds")

    # 1) Permisos (con tokens de Facebook se pueden ver; con los de Instagram, se sabe al probar).
    try:
        permisos = client.permissions()
    except InstagramError:
        permisos = None
    antes = est.operativo
    if permisos is not None:
        faltan = [p for p in PERMISOS if p not in permisos]
        est.permisos = not faltan
        if faltan:
            est.aviso = ("Al token le faltan permisos para contestar comentarios por mensaje: " + ", ".join(faltan)
                         + ". Genera uno nuevo con ellos y pégalo en el secreto IG_ACCESS_TOKEN.")
            est.save(now)
            return [est.aviso]

    # 2) Comentarios nuevos de cada publicación reciente.
    enviados = 0
    est.lectura = True
    for rec in recientes:
        post = posts.get(str(rec.get("post_id")))
        try:
            comentarios = client.comments(str(rec["media_id"]))
        except InstagramError as exc:
            if sin_permiso(exc):
                est.lectura, est.aviso = False, f"Instagram no deja leer los comentarios: {exc}"
                lines.append(est.aviso)
                break
            lines.append(f"Aviso: no se pudieron leer los comentarios de «{rec.get('post_id')}»: {exc}")
            continue
        for c in comentarios:
            cid = str(c.get("id") or "")
            if not cid or cid in est.atendidos:
                continue
            autor = c.get("from") or {}
            usuario = c.get("username") or autor.get("username") or "?"
            hecho = {"post_id": rec.get("post_id"), "at": now.isoformat(timespec="seconds"), "usuario": usuario}
            when = _fecha(c.get("timestamp"))
            if str(autor.get("id") or "") == str(client.ig_user_id):
                est.atendidos[cid] = {**hecho, "resultado": "propio"}
                continue
            if when and now - when > timedelta(days=7):
                est.atendidos[cid] = {**hecho, "resultado": "fuera de plazo"}
                continue
            if not pide_enlace(c.get("text") or "", palabras):
                est.atendidos[cid] = {**hecho, "resultado": "sin palabra clave"}
                continue
            try:
                client.private_reply(cid, mensaje_para(post, settings.brand))
            except InstagramError as exc:
                if sin_permiso(exc):
                    # No se apunta el comentario: en cuanto Instagram deje (permisos, app publicada), se envía.
                    est.envio = f"bloqueado: {exc}"
                    est.aviso = f"Instagram no deja contestar por mensaje: {exc}"
                    lines.append(est.aviso)
                    est.save(now)
                    return lines
                est.fallos[cid] = est.fallos.get(cid, 0) + 1
                if est.fallos[cid] >= MAX_FALLOS:
                    est.atendidos[cid] = {**hecho, "resultado": f"error: {exc}"}
                lines.append(f"Aviso: no se pudo mandar el enlace a @{usuario}: {exc}")
                continue
            est.atendidos[cid] = {**hecho, "resultado": "enlace enviado"}
            est.envio, est.aviso = "ok", None
            enviados += 1
            publica = str(cfg.get("respuesta_publica") or "").strip()
            if publica:
                try:
                    client.reply_comment(cid, publica)
                except InstagramError as exc:
                    lines.append(f"Aviso: no se pudo contestar en público a @{usuario}: {exc}")
            lines.append(f"Enlace enviado por mensaje a @{usuario} («{rec.get('post_id')}»).")
    if est.lectura and not str(est.envio or "").startswith("bloqueado"):
        est.aviso = None
    est.save(now)
    if est.operativo and not antes:
        lines.append("Contestar comentarios por mensaje está listo: la invitación a comentar «PRECIO» sale desde "
                     "la próxima publicación.")
    if enviados == 0 and not lines:
        lines.append("Comentarios revisados: ninguno nuevo pide el enlace.")
    return lines
