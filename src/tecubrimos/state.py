"""Registro de lo que ya se ha publicado (state/published.json), para no repetir nunca."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class State:
    path: Path
    published: list[dict] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "State":
        path = Path(path)
        if not path.exists():
            return cls(path=path)
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
        return cls(path=path, published=data.get("published", []), failures=data.get("failures", []))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "published": self.published, "failures": self.failures[-50:]}
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def published_ids(self) -> set[str]:
        return {p["post_id"] for p in self.published}

    def is_published(self, post_id: str) -> bool:
        return post_id in self.published_ids()

    def slot_done(self, slot_key: str) -> bool:
        return any(p.get("slot") == slot_key for p in self.published)

    def record(self, post_id: str, slot_key: str | None, media_id: str, permalink: str | None,
               formato: str, when: datetime) -> None:
        self.published.append({
            "post_id": post_id,
            "slot": slot_key,
            "media_id": media_id,
            "permalink": permalink,
            "formato": formato,
            "published_at": when.isoformat(timespec="seconds"),
        })

    def record_failure(self, post_id: str, slot_key: str | None, error: str, when: datetime) -> None:
        self.failures.append({
            "post_id": post_id,
            "slot": slot_key,
            "error": error[:500],
            "at": when.isoformat(timespec="seconds"),
        })

    def recent_failures(self, post_id: str) -> int:
        return sum(1 for f in self.failures if f.get("post_id") == post_id)

    # ── Historias de los reels (van dentro del registro del reel: «historia») ──
    @staticmethod
    def story_key(post_id: str) -> str:
        """Clave con la que se apuntan los fallos al subir la historia de una pieza."""
        return f"{post_id}#historia"

    def last_record(self, post_id: str) -> dict | None:
        return next((p for p in reversed(self.published) if p.get("post_id") == post_id), None)

    def record_story(self, post_id: str, media_id: str, enlace: str, when: datetime) -> None:
        rec = self.last_record(post_id)
        if rec is not None:
            rec["historia"] = {"media_id": media_id, "enlace": enlace,
                               "published_at": when.isoformat(timespec="seconds")}

    def story_done(self, post_id: str) -> bool:
        rec = self.last_record(post_id)
        return bool(rec and rec.get("historia"))
