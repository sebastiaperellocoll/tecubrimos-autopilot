"""Token de Instagram que se renueva solo, guardado cifrado en el repositorio.

Los tokens de «Instagram API with Instagram Login» caducan a los 60 días y, al renovarlos,
Instagram devuelve un token nuevo. GitHub no deja que un flujo de trabajo cambie sus propios
secretos sin una clave de administrador, así que el token renovado se guarda aquí:

    state/ig-token.enc

cifrado con AES-256-GCM. La clave se deriva del secreto IG_ACCESS_TOKEN que pegaste una vez en
GitHub y que no cambia nunca; sin ese secreto, el archivo no sirve de nada aunque el repositorio
sea público. Si un día generas un token nuevo y lo pegas en el secreto, manda el secreto: el
archivo antiguo deja de poder descifrarse y se ignora.
"""
from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOKEN_FILE = Path("state") / "ig-token.enc"
_AAD = b"tecubrimos-ig-token-v1"


def _key(secret_token: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"tecubrimos-autopilot", info=_AAD).derive(
        secret_token.encode("utf-8"))


def _path(root: Path) -> Path:
    return Path(root) / TOKEN_FILE


def load(root: Path, secret_token: str) -> str:
    """Token vigente: el renovado si existe y se puede descifrar con el secreto; si no, el del secreto."""
    path = _path(root)
    if not secret_token or not path.exists():
        return secret_token
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        blob = json.loads(path.read_text(encoding="utf-8"))
        nonce = base64.b64decode(blob["nonce"])
        data = base64.b64decode(blob["datos"])
        return AESGCM(_key(secret_token)).decrypt(nonce, data, _AAD).decode("utf-8")
    except Exception:  # secreto cambiado a mano, archivo dañado o sin la librería: manda el secreto
        return secret_token


def save(root: Path, secret_token: str, token: str, expires_in: int | None = None,
         now: datetime | None = None) -> Path:
    """Cifra y guarda el token renovado. Solo las fechas quedan legibles, para poder vigilarlas."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    now = now or datetime.now(timezone.utc)
    nonce = os.urandom(12)
    data = AESGCM(_key(secret_token)).encrypt(nonce, token.encode("utf-8"), _AAD)
    blob = {
        "version": 1,
        "renovado": now.isoformat(timespec="seconds"),
        "caduca": (now + timedelta(seconds=int(expires_in))).isoformat(timespec="seconds") if expires_in else None,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "datos": base64.b64encode(data).decode("ascii"),
    }
    path = _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(blob, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def info(root: Path) -> dict:
    """Fechas de la última renovación (sin descifrar nada)."""
    path = _path(root)
    if not path.exists():
        return {}
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
        return {"renovado": blob.get("renovado"), "caduca": blob.get("caduca")}
    except Exception:
        return {}


def current_token(settings) -> str:
    """Token con el que hay que llamar a la API ahora mismo."""
    return load(settings.root, settings.get_env("IG_ACCESS_TOKEN") or "")


def describe_token(token: str | None) -> str:
    """Describe qué hay en el secreto sin mostrar ningún carácter del token."""
    t = (token or "").strip()
    n = len(t)
    if not t:
        return "El secreto IG_ACCESS_TOKEN está vacío."
    if t.isdigit():
        return (f"El secreto IG_ACCESS_TOKEN tiene solo números ({n} cifras): es un identificador "
                "(de la app, de la cuenta o de la configuración), no un token. El token se copia con "
                "el botón «Generar token» junto a la cuenta de Instagram y tiene más de 100 caracteres.")
    if any(c.isspace() for c in t) or t[0] in "\"'" or t[-1] in "\"'":
        return "El secreto IG_ACCESS_TOKEN lleva espacios o comillas: pega solo el token, sin nada más."
    if t.startswith("EAA"):
        return (f"El secreto IG_ACCESS_TOKEN es un token de Meta de usuario del sistema ({n} caracteres), pero "
                "Meta no lo acepta: puede estar incompleto o revocado. Genera uno nuevo y pégalo entero.")
    if t.startswith("IG"):
        return (f"El secreto IG_ACCESS_TOKEN parece un token de Instagram ({n} caracteres), pero Meta no lo "
                "acepta: puede estar incompleto o caducado. Genera uno nuevo y pégalo entero.")
    if n < 60:
        return f"El secreto IG_ACCESS_TOKEN es demasiado corto para ser un token ({n} caracteres)."
    return f"El secreto IG_ACCESS_TOKEN no tiene el formato de un token de Instagram ({n} caracteres)."
