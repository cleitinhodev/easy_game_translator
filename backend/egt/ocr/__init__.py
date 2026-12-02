"""Registro dos motores de OCR (todos opcionais, importados sob demanda)."""
from __future__ import annotations

import logging
import threading
from typing import Optional

from .base import OcrBackend, OcrError, OcrResult, boxes_to_text
from .easy import EasyOcrBackend
from .paddle import PaddleOcrBackend
from .rapid import RapidOcrBackend
from .tesseract import TesseractBackend, find_tesseract
from .winocr import WindowsOcrBackend

log = logging.getLogger(__name__)

BACKENDS: dict[str, type[OcrBackend]] = {
    cls.id: cls for cls in (TesseractBackend, RapidOcrBackend, EasyOcrBackend,
                            PaddleOcrBackend, WindowsOcrBackend)
}


# ordem de preferência (desempate na lista e na escolha automática do motor)
FALLBACK_ORDER = ("tesseract", "rapidocr", "easyocr", "paddleocr", "winocr")


def engine_availability(engine_id: str, tesseract_path: str = "") -> tuple[bool, str]:
    """Detecção REAL de um motor: biblioteca instalada e, no Tesseract, também o executável.
    4.1 beta 3: a mesma regra vale para a lista da aba OCR, para a escolha automática e para o pipeline."""
    cls = BACKENDS.get(engine_id)
    if cls is None:
        return False, "desconhecido"
    try:
        ok, detail = cls.availability()
        if ok and engine_id == "tesseract" and find_tesseract(tesseract_path or "") is None:
            ok, detail = False, "pytesseract ok, mas o executável do Tesseract não foi encontrado"
    except Exception as exc:  # nunca quebra
        ok, detail = False, f"erro: {exc}"
    return ok, detail


def _order_key(engine_id: str) -> int:
    return FALLBACK_ORDER.index(engine_id) if engine_id in FALLBACK_ORDER else len(FALLBACK_ORDER)


def status(tesseract_path: str = "") -> list[dict]:
    """[{id, name, available, detail, pip_hint, note}] para a tela de configurações.
    4.1 beta 3: os motores instalados de verdade vêm primeiro; os outros continuam na lista como "não instalado"."""
    out = []
    for cls in BACKENDS.values():
        ok, detail = engine_availability(cls.id, tesseract_path)
        out.append({"id": cls.id, "name": cls.name, "available": ok, "detail": detail,
                    "pip_hint": cls.pip_hint, "note": cls.note})
    out.sort(key=lambda e: (not e["available"], _order_key(e["id"])))
    return out


class OcrRegistry:
    """Cria e guarda uma instância por motor; `options` vem das configurações."""

    def __init__(self, options_provider=None):
        self._opts = options_provider or (lambda: {})
        self._inst: dict[str, OcrBackend] = {}
        self._lock = threading.Lock()

    def get(self, engine_id: str) -> OcrBackend:
        cls = BACKENDS.get(engine_id)
        if cls is None:
            raise OcrError(f"Motor de OCR desconhecido: {engine_id}")
        ok, detail = cls.availability()
        if not ok:
            raise OcrError(f"{cls.name} indisponível: {detail}. Instale com: {cls.pip_hint}")
        with self._lock:
            inst = self._inst.get(engine_id)
            if inst is None:
                inst = cls(self._opts())
                self._inst[engine_id] = inst
            return inst

    # ordem de preferência quando o motor escolhido não está utilizável
    FALLBACK_ORDER = FALLBACK_ORDER

    def usable(self, engine_id: str) -> bool:
        """Instalado E pronto para uso (o Tesseract também precisa do executável)."""
        try:
            path = self._opts().get("tesseract_path", "") or ""
        except Exception:  # noqa: BLE001
            path = ""
        return engine_availability(engine_id, path)[0]

    def status(self) -> list[dict]:
        """status() com o caminho do Tesseract configurado pelo usuário."""
        try:
            path = self._opts().get("tesseract_path", "") or ""
        except Exception:  # noqa: BLE001
            path = ""
        return status(path)

    def first_usable(self, preferred: str = "") -> Optional[str]:
        """O motor preferido se estiver utilizável; senão o primeiro utilizável; senão None."""
        order = [preferred] if preferred else []
        order += [e for e in self.FALLBACK_ORDER if e != preferred]
        order += [e for e in BACKENDS if e not in order]
        for eid in order:
            if self.usable(eid):
                return eid
        return None

    def get_or_fallback(self, engine_id: str) -> OcrBackend:
        """Como get(), mas se o motor escolhido não estiver utilizável usa o primeiro que estiver."""
        if not self.usable(engine_id):
            alt = self.first_usable(engine_id)
            if alt and alt != engine_id:
                log.warning("OCR '%s' indisponível; usando '%s'", engine_id, alt)
                engine_id = alt
        return self.get(engine_id)

    def reset(self, engine_id: Optional[str] = None) -> None:
        """Descarta instâncias (ex.: depois de mudar o caminho do Tesseract)."""
        with self._lock:
            if engine_id:
                self._inst.pop(engine_id, None)
            else:
                self._inst.clear()


__all__ = ["BACKENDS", "FALLBACK_ORDER", "engine_availability", "OcrBackend", "OcrError", "OcrResult", "OcrRegistry", "status",
           "find_tesseract", "boxes_to_text", "TesseractBackend"]
