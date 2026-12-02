"""Leitura e gravação seguras dos arquivos do usuário (4.1 beta 2).

Safe I/O for user files: tolerant JSON reading (UTF-8 with/without BOM, UTF-16), atomic writes and a
".bad-<data>" backup instead of silently wiping a damaged file. Every repair is recorded in NOTICES so the
interface can tell the user what happened (once, at startup).

Regras / rules:
- read_json(): nunca levanta por conteúdo ruim → (dados, erro). Arquivo ausente = (None, None).
- backup_bad(): copia o arquivo original para "<nome>.bad-AAAAMMDD-HHMMSS" (guarda só os BAD_KEEP mais novos).
- atomic_write_text(): grava num .tmp ao lado e troca com os.replace (nunca deixa um arquivo pela metade).
- ensure_dir(): se no lugar da pasta existir um ARQUIVO, ele vai para .bad-<data> e a pasta é criada.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

BAD_KEEP = 3                     # cópias .bad-* guardadas por arquivo (as mais antigas são apagadas)
NOTICES: list[dict] = []         # avisos para a interface: {"code", "file", "backup"}
_lock = threading.Lock()


def notice(code: str, path: Path | str, backup: Optional[Path | str] = None) -> None:
    item = {"code": code, "file": Path(path).name, "backup": str(backup) if backup else ""}
    with _lock:
        if item not in NOTICES:
            NOTICES.append(item)
    log.warning("aviso %s: %s (cópia: %s)", code, Path(path).name, item["backup"] or "-")


def notices() -> list[dict]:
    with _lock:
        return [dict(n) for n in NOTICES]


def decode_text(data: bytes) -> str:
    """Bytes → texto: UTF-16 com BOM, UTF-8 com ou sem BOM (Bloco de Notas antigo grava com BOM)."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def read_json(path: Path | str) -> tuple[Any, Optional[str]]:
    """(dados, erro). Ausente → (None, None); ilegível/JSON inválido → (None, "motivo")."""
    p = Path(path)
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError as exc:                       # ex.: é uma pasta, sem permissão
        return None, f"{type(exc).__name__}: {exc}"
    try:
        return json.loads(decode_text(raw)), None
    except (UnicodeDecodeError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def bad_name(path: Path) -> Path:
    base = path.with_name(f"{path.name}.bad-{_stamp()}")
    out, n = base, 2
    while out.exists():
        out = path.with_name(f"{base.name}-{n}")
        n += 1
    return out


def bad_copies(path: Path | str) -> list[Path]:
    p = Path(path)
    try:
        return sorted((f for f in p.parent.iterdir() if f.name.startswith(p.name + ".bad-")), key=lambda f: f.name)
    except OSError:
        return []


def _prune(path: Path) -> None:
    olds = bad_copies(path)[:-BAD_KEEP]
    for f in olds:
        try:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        except OSError:
            pass


def backup_bad(path: Path | str, move: bool = False) -> Optional[Path]:
    """Guarda o original danificado ao lado (cópia, ou move=True para tirar do caminho). Devolve o caminho da cópia."""
    p = Path(path)
    if not p.exists():
        return None
    dst = bad_name(p)
    try:
        if move:
            os.replace(p, dst)
        elif p.is_dir():
            shutil.copytree(p, dst)
        else:
            shutil.copy2(p, dst)
    except OSError as exc:
        log.error("não foi possível guardar a cópia de %s: %s", p.name, exc)
        return None
    _prune(p)
    return dst


def atomic_write_text(path: Path | str, text: str, private: bool = False) -> None:
    """Grava inteiro ou nada: arquivo temporário na mesma pasta + os.replace. Levanta OSError."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        if private and os.name != "nt":
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_json(path: Path | str, data: Any, private: bool = False) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2), private=private)


def ensure_dir(path: Path | str) -> Path:
    """Cria a pasta; se existir um ARQUIVO com esse nome, move-o para .bad-<data> (com aviso) e cria a pasta."""
    p = Path(path)
    if p.exists() and not p.is_dir():
        dst = backup_bad(p, move=True)
        notice("file_repaired", p, dst)
    p.mkdir(parents=True, exist_ok=True)
    return p
