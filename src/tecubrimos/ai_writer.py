"""Redactor opcional con Claude (API de Anthropic): propone nuevas piezas para rellenar la cola.

Las propuestas se validan con las mismas reglas que el contenido escrito a mano y,
por defecto, llegan como Pull Request para que una persona las apruebe (es publicidad
de seguros: conviene que alguien de la correduría la lea antes de publicarla).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

import requests
import yaml

from .config import Settings, load_yaml
from .content import load_posts, post_from_dict, validate_posts

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"

SYSTEM = """Eres el redactor de redes sociales de «Te Cubrimos», marca comercial de Servibroker Perelló Correduría de Seguros, S.L. (Inca, Mallorca).
Escribes publicaciones de Instagram sobre seguros de salud, vida y decesos para un público de toda España: textos que sirvan a cualquier lector, sin centrarlos en una región (la correduría tiene sus oficinas en Mallorca).

Voz: cercana, cálida y clara; tuteo; frases cortas; cero jerga sin explicar; todo en castellano: nada de catalán ni de mallorquín (ni «bon dia», «Bon Nadal» o «padrins»), para llegar a más público.
El nombre de la marca es una respuesta: puedes cerrar alguna pieza con «Te cubrimos», sin abusar.
Reglas obligatorias (es publicidad de una correduría de seguros):
- No inventes datos. Solo puedes usar cifras que estén en la lista DATOS, citando su fuente en «fuentes» y en la diapositiva.
- No prometas precios, descuentos ni plazos. No digas «el mejor», «el más barato» ni «gratis».
- No asustes: nada de alarmismo con la muerte o la enfermedad. Con decesos, delicadeza y respeto.
- No des consejo médico ni fiscal personalizado: remite a la gestoría o al asesor cuando proceda.
- Las coberturas dependen de cada aseguradora: usa «según la póliza» / «según lo contratado» cuando corresponda.
- No menciones aseguradoras concretas ni hagas comparativas con nombres de competidores.
- No uses testimonios ni opiniones de clientes inventados.
- Somos correduría, no aseguradora: nunca digas ni insinúes que Te Cubrimos paga siniestros o asume el riesgo; la cobertura la da la aseguradora según la póliza.
"""

SCHEMA_HELP = """Devuelve SOLO un bloque ```yaml``` con una lista de publicaciones con esta forma exacta:

- id: ia-AAAAMM-slug-corto        # minúsculas, números y guiones
  titulo: "Título interno"
  producto: salud | vida | decesos | marca
  formato: imagen | carrusel | reel  # imagen = 1 diapositiva; carrusel = 3-6; reel = 3-5
  hashtags: salud | vida | decesos | marca | autonomos | hipoteca | empresas | familias
  fuentes: ["Fuente exacta de DATOS"]   # solo si usas un dato
  diapositivas:
    - plantilla: portada   # campos: etiqueta, titulo, subtitulo
    - plantilla: dato      # campos: etiqueta, cifra, unidad, texto, fuente
    - plantilla: lista     # campos: etiqueta, titulo, puntos (3-5), numerada (true/false), nota
    - plantilla: mito      # campos: etiqueta, mito, realidad
    - plantilla: frase     # campos: frase, firma
    - plantilla: compara   # campos: etiqueta, titulo, izquierda{titulo,puntos}, derecha{titulo,puntos}, nota
    - plantilla: texto     # campos: etiqueta, titulo, cuerpo
    - plantilla: cta       # campos: titulo, texto, boton ; úsala como última diapositiva de carruseles y reels
  texto:
    gancho: "Primera línea del caption (máx. 120 caracteres)"
    cuerpo: |
      Dos o tres párrafos cortos. No pongas hashtags, enlaces ni el pie legal: se añaden solos.

En títulos puedes destacar 1-3 palabras con *asteriscos*. Títulos de máximo 8 palabras; puntos de lista de máximo 9 palabras.
Pon siempre las cadenas entre comillas dobles y no uses comillas dobles dentro (usa «»)."""


def build_prompt(settings: Settings, n: int, existing_titles: list[str], facts: list[dict]) -> str:
    facts_txt = "\n".join(f"- {f['dato']} (Fuente: {f['fuente']})" for f in facts)
    titles = "\n".join(f"- {t}" for t in existing_titles[-80:])
    month = date.today().strftime("%Y%m")
    return f"""Escribe {n} publicaciones NUEVAS para la cola de Te Cubrimos.
Reparto aproximado: 40 % salud, 30 % vida, 20 % decesos, 10 % marca. Mezcla formatos (imagen, carrusel y 1-2 reels).
Usa ids que empiecen por «ia-{month}-».

DATOS (únicas cifras permitidas):
{facts_txt}

YA PUBLICADO O EN COLA (no repitas temas):
{titles}

{SCHEMA_HELP}"""


def _extract_yaml(text: str) -> Any:
    m = re.search(r"```(?:yaml)?\s*\n(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    return yaml.safe_load(raw)


def generate_drafts(settings: Settings, n: int = 8, *, api_key: str | None = None, model: str | None = None,
                    session: Any = None, timeout: int = 180) -> tuple[list[dict], list[str]]:
    """Pide a Claude `n` piezas nuevas. Devuelve (válidas, errores)."""
    api_key = api_key or settings.get_env("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("Falta ANTHROPIC_API_KEY para usar el redactor automático.")
    model = model or settings.get_env("TECUBRIMOS_AI_MODEL") or DEFAULT_MODEL
    posts = load_posts(settings.content_file)
    facts = (load_yaml(settings.facts_file) or {}).get("datos", [])
    prompt = build_prompt(settings, n, [p.titulo for p in posts], facts)
    session = session or requests.Session()
    resp = session.post(
        API_URL,
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        data=json.dumps({
            "model": model,
            "max_tokens": 12000,
            "system": SYSTEM,
            "messages": [{"role": "user", "content": prompt}],
        }),
        timeout=timeout,
    )
    data = resp.json()
    if resp.status_code >= 400:
        raise RuntimeError(f"La API de Anthropic respondió {resp.status_code}: {data}")
    text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
    items = _extract_yaml(text) or []
    if not isinstance(items, list):
        raise RuntimeError("La respuesta no contiene una lista YAML de publicaciones.")
    hashtags = load_yaml(settings.hashtags_file)
    existing_ids = {p.id for p in posts}
    good: list[dict] = []
    errors: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            post = post_from_dict(item)
        except Exception as exc:  # estructura rota
            errors.append(f"descartada: {exc}")
            continue
        errs = validate_posts([post], hashtags)
        if post.id in existing_ids:
            errs.append(f"[{post.id}] id repetido")
        if errs:
            errors += errs
            continue
        existing_ids.add(post.id)
        good.append(item)
    return good, errors


def append_to_queue(settings: Settings, drafts: list[dict]) -> int:
    """Añade las piezas al final de content/posts.yaml (sin tocar el resto del archivo)."""
    if not drafts:
        return 0
    block = yaml.safe_dump(drafts, allow_unicode=True, sort_keys=False, width=110, default_flow_style=False)
    block = "\n".join(line for line in block.splitlines())
    header = f"\n# ═══════ Propuestas del redactor automático ({date.today().isoformat()}) ═══════\n"
    with open(settings.content_file, "a", encoding="utf-8") as fh:
        fh.write(header + block + "\n")
    return len(drafts)
