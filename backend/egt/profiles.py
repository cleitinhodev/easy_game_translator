"""Perfis por jogo (JSON na pasta de configuração) e sessão automática.

Per-game profiles: regions, OCR engine, alphabet, target language, preprocessing, interval, box geometry.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import paths, safeio
from .capture.screen import normalize_bbox
from .languages import ALPHABETS, DEFAULT_ALPHABET, LANG_NAMES, NAME_TO_CODE
from .preprocess import PreprocessOptions

log = logging.getLogger(__name__)

LAST_SESSION = "_last_session"


def _bbox(v: Any) -> Optional[list[int]]:
    b = normalize_bbox(v) if v else None
    return list(b) if b else None


@dataclass
class Profile:
    name: str = "Padrão"
    mode: str = "single"                 # 'single' | 'dual'
    region_single: Optional[list[int]] = None
    region_a: Optional[list[int]] = None
    region_b: Optional[list[int]] = None
    ocr_engine: str = "tesseract"
    alphabet: str = DEFAULT_ALPHABET
    target: str = "pt"
    interval: float = 1.0
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)
    font_size: int = 16
    font_family: str = "default"         # id da família de fonte do texto traduzido (lista no front-end)
    box_geometry: str = ""               # '550x320+100+100'
    box_open: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "mode": self.mode,
            "region_single": self.region_single, "region_a": self.region_a, "region_b": self.region_b,
            "ocr_engine": self.ocr_engine, "alphabet": self.alphabet, "target": self.target,
            "interval": self.interval, "preprocess": self.preprocess.to_dict(),
            "font_size": self.font_size, "font_family": self.font_family, "box_geometry": self.box_geometry, "box_open": self.box_open,
        }

    @classmethod
    def from_dict(cls, d: dict | None) -> "Profile":
        d = d or {}
        p = cls()
        p.name = str(d.get("name") or p.name)[:60]
        p.mode = "dual" if d.get("mode") == "dual" else "single"
        p.region_single = _bbox(d.get("region_single"))
        p.region_a = _bbox(d.get("region_a"))
        p.region_b = _bbox(d.get("region_b"))
        p.ocr_engine = str(d.get("ocr_engine") or p.ocr_engine)
        alpha = d.get("alphabet", p.alphabet)
        p.alphabet = alpha if alpha in ALPHABETS else DEFAULT_ALPHABET
        tgt = d.get("target", p.target)
        p.target = NAME_TO_CODE.get(tgt, tgt) if tgt not in LANG_NAMES else tgt   # aceita nomes do v2
        if p.target not in LANG_NAMES:
            p.target = "pt"
        try:
            p.interval = max(0.2, min(5.0, float(d.get("interval", p.interval))))
            p.font_size = max(8, min(72, int(d.get("font_size", p.font_size))))
        except (TypeError, ValueError):
            pass
        ff = str(d.get("font_family") or "default")
        p.font_family = ff if re.fullmatch(r"[a-z0-9_-]{1,32}", ff) else "default"      # só um id simples (nunca CSS)
        p.preprocess = PreprocessOptions.from_dict(d.get("preprocess"))
        p.box_geometry = str(d.get("box_geometry") or "")
        p.box_open = bool(d.get("box_open", False))
        return p

    def channels(self) -> dict[str, tuple]:
        """Canais ativos → bbox. 'uni' (modo único) ou 'a'/'b' (modo dual)."""
        out: dict[str, tuple] = {}
        if self.mode == "dual":
            if self.region_a:
                out["a"] = tuple(self.region_a)
            if self.region_b:
                out["b"] = tuple(self.region_b)
        elif self.region_single:
            out["uni"] = tuple(self.region_single)
        return out


# nomes de dispositivo do Windows: "CON.json", "nul.json"… não são arquivos de verdade
_WIN_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                           *(f"LPT{i}" for i in range(1, 10))})


def slug(name: str) -> str:
    """Nome do perfil → nome de arquivo seguro (o nome real fica DENTRO do JSON)."""
    s = re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip().replace(" ", "_")
    s = s.lstrip("_")[:60].rstrip(". ")          # "_…" é reservado (sessão automática); ponto/espaço no fim: Windows
    if not s:
        return "perfil"
    if s.split(".")[0].upper() in _WIN_RESERVED:
        s += "_perfil"
    return s


class ProfileStore:
    def __init__(self, directory: Optional[Path] = None):
        self.dir = Path(directory) if directory else paths.profiles_dir()
        safeio.ensure_dir(self.dir)

    # 4.1 beta 2: o perfil é encontrado pelo NOME guardado no JSON (sem diferenciar maiúsculas), não pelo nome do
    # arquivo — "Jogo 1" e "Jogo_1" não viram mais o mesmo arquivo, e excluir um não apaga o outro.
    def _entries(self) -> list[tuple[Path, str]]:
        out = []
        for f in sorted(self.dir.glob("*.json")):
            if f.stem == LAST_SESSION:
                continue
            data, err = safeio.read_json(f)
            if err is not None:
                continue
            out.append((f, str((data.get("name") if isinstance(data, dict) else "") or f.stem)))
        return out

    def _find(self, name: str) -> Optional[Path]:
        key = (name or "").strip().casefold()
        for f, n in self._entries():
            if n.strip().casefold() == key:
                return f
        return None

    def _new_file(self, name: str) -> Path:
        base = slug(name)
        try:
            taken = {f.name.casefold() for f in self.dir.iterdir()}
        except OSError:
            taken = set()
        taken.add(f"{LAST_SESSION}.json".casefold())
        cand, n = f"{base}.json", 2
        while cand.casefold() in taken:
            cand, n = f"{base}-{n}.json", n + 1
        return self.dir / cand

    def exists(self, name: str) -> bool:
        return self._find(name) is not None

    def list(self) -> list[str]:
        return [n for _f, n in self._entries()]

    def save(self, profile: Profile) -> Path:
        f = self._find(profile.name) or self._new_file(profile.name)
        safeio.atomic_write_json(f, profile.to_dict())
        return f

    def load(self, name: str) -> Optional[Profile]:
        f = self._find(name)
        if f is None:
            return None
        data, err = safeio.read_json(f)
        if err is not None or not isinstance(data, dict):
            log.warning("perfil %r ilegível: %s", name, err)
            return None
        try:
            return Profile.from_dict(data)
        except (TypeError, ValueError, AttributeError) as exc:
            log.warning("perfil %r ilegível: %s", name, exc)
            return None

    def delete(self, name: str) -> bool:
        f = self._find(name)
        if f is None:
            return False
        try:
            f.unlink()
            return True
        except OSError:
            return False

    # sessão automática (gravação atômica: queda no meio não deixa o arquivo pela metade)
    def save_last(self, profile: Profile) -> None:
        safeio.atomic_write_json(self.dir / f"{LAST_SESSION}.json", profile.to_dict())

    def load_last(self) -> Optional[Profile]:
        data, err = safeio.read_json(self.dir / f"{LAST_SESSION}.json")
        if err is not None or not isinstance(data, dict):
            return None
        try:
            return Profile.from_dict(data)
        except (TypeError, ValueError, AttributeError):
            return None
