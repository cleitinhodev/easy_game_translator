"""Banco SQLite compartilhado (cache de tradução + histórico). Thread-safe via lock.

Shared SQLite database (translation cache + history).
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional

from . import safeio

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS translations (
    text_norm TEXT NOT NULL,
    src TEXT NOT NULL,
    tgt TEXT NOT NULL,
    engine TEXT NOT NULL,
    result TEXT NOT NULL,
    created REAL NOT NULL,
    last_used REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (text_norm, src, tgt, engine)
);
CREATE INDEX IF NOT EXISTS idx_tr_last_used ON translations(last_used);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    channel TEXT NOT NULL DEFAULT 'uni',
    original TEXT NOT NULL,
    translated TEXT NOT NULL,
    src TEXT NOT NULL DEFAULT '',
    tgt TEXT NOT NULL DEFAULT '',
    engine TEXT NOT NULL DEFAULT '',
    from_cache INTEGER NOT NULL DEFAULT 0,
    profile TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_hist_ts ON history(ts);
"""


class Database:
    """Uma conexão única protegida por lock (uso leve, várias threads)."""

    def __init__(self, path: Optional[Path | str] = None):
        self.path = str(path) if path is not None else ":memory:"
        self._lock = threading.RLock()
        with self._lock:
            try:
                self._conn = self._open(self.path)
            except (sqlite3.DatabaseError, OSError) as exc:
                # 4.1 beta 2: o banco só guarda cache e histórico (descartável). Danificado (ou uma pasta no lugar dele)
                # → guarda o original como .bad-<data>, recria e avisa — antes o app nunca mais abria.
                log.error("banco %s ilegível (%s): recriando", Path(self.path).name, exc)
                bak = self._quarantine(self.path)
                try:
                    self._conn = self._open(self.path)
                except (sqlite3.DatabaseError, OSError) as exc2:
                    log.error("não foi possível recriar o banco (%s): usando banco temporário em memória", exc2)
                    self.path = ":memory:"
                    self._conn = self._open(self.path)
                safeio.notice("db_reset", path or "egt.sqlite3", bak)

    @staticmethod
    def _open(path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        try:
            conn.row_factory = sqlite3.Row
            if path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
        except Exception:
            conn.close()
            raise
        return conn

    @staticmethod
    def _quarantine(path: str) -> Optional[Path]:
        if path == ":memory:":
            return None
        p = Path(path)
        bak = safeio.backup_bad(p, move=True)
        for extra in ("-wal", "-shm", "-journal"):          # sobras do SQLite do arquivo antigo
            side = p.with_name(p.name + extra)
            if side.exists():
                try:
                    os.replace(side, Path(str(bak) + extra) if bak else side.with_name(side.name + ".bad"))
                except OSError:
                    pass
        return bak

    def execute(self, sql: str, params: Iterable = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            rows = cur.fetchall()
            self._conn.commit()
            return rows

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:  # pragma: no cover
                pass
