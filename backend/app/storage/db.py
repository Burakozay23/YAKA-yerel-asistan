"""SQLite veritabanı: şifre hash'i, oturumlar ve audit (işlem) kaydı.

Tek kullanıcılı, tek süreçli bir uygulama olduğu için basit bir kilitle
korunan tek bağlantı yeterlidir.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS auth (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    password_hash TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    task_id TEXT,
    tool TEXT NOT NULL,
    source TEXT,
    params TEXT,
    risk TEXT,
    decision TEXT,
    status TEXT,
    duration_ms INTEGER,
    error TEXT
);
"""

_MAX_PARAM_CHARS = 300


def _summarize_params(params: dict[str, Any]) -> str:
    """Parametreleri audit için kısaltır. Uzun metinler (dosya içeriği) yazılmaz, sadece uzunluğu."""
    safe: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, str) and len(value) > 120:
            safe[key] = f"<{len(value)} karakter>"
        else:
            safe[key] = value
    text = json.dumps(safe, ensure_ascii=False, default=str)
    return text[:_MAX_PARAM_CHARS]


class Database:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------ şifre
    def get_password_hash(self) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT password_hash FROM auth WHERE id = 1").fetchone()
        return row["password_hash"] if row else None

    def set_password_hash(self, password_hash: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO auth (id, password_hash, updated_at) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET password_hash = excluded.password_hash, "
                "updated_at = excluded.updated_at",
                (password_hash, time.time()),
            )
            self._conn.commit()

    # ------------------------------------------------------------ oturumlar
    def add_session(self, token_hash: str, expires_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (token_hash, created_at, expires_at) VALUES (?, ?, ?)",
                (token_hash, time.time(), expires_at),
            )
            self._conn.commit()

    def get_session_expiry(self, token_hash: str) -> float | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT expires_at FROM sessions WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        return row["expires_at"] if row else None

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            self._conn.commit()

    def delete_all_sessions(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions")
            self._conn.commit()

    def purge_expired_sessions(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
            self._conn.commit()

    # ------------------------------------------------------------ audit
    def add_audit(
        self,
        *,
        task_id: str | None,
        tool: str,
        source: str,
        params: dict[str, Any],
        risk: str,
        decision: str,
        status: str,
        duration_ms: int | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit (ts, task_id, tool, source, params, risk, decision, status, "
                "duration_ms, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    time.time(),
                    task_id,
                    tool,
                    source,
                    _summarize_params(params),
                    risk,
                    decision,
                    status,
                    duration_ms,
                    error,
                ),
            )
            self._conn.commit()

    def recent_audit(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
