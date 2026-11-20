"""Histórico de tarefas (SQLite) e registro de transmissões remotas.

O banco guarda metadados (nome do documento, datas, estado, idioma, motores, métricas resumidas).
Textos completos ficam em results/<job>.json; originais e prévias em documents/<job>/.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

_COLUMNS = (
    "id", "created_at", "updated_at", "completed_at", "state", "stage", "source",
    "doc_name", "doc_extension", "doc_media_type", "doc_size", "doc_sha256", "page_count",
    "language", "engines", "char_count", "engine_confidence", "quality_level",
    "error_code", "error_message", "result_available", "documents_available", "pipeline_fingerprint",
)


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    state TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    source TEXT NOT NULL,
                    doc_name TEXT NOT NULL,
                    doc_extension TEXT,
                    doc_media_type TEXT,
                    doc_size INTEGER NOT NULL,
                    doc_sha256 TEXT,
                    page_count INTEGER,
                    language TEXT,
                    engines TEXT,
                    char_count INTEGER,
                    engine_confidence REAL,
                    quality_level TEXT,
                    error_code TEXT,
                    error_message TEXT,
                    result_available INTEGER NOT NULL DEFAULT 0,
                    documents_available INTEGER NOT NULL DEFAULT 0,
                    pipeline_fingerprint TEXT
                );
                CREATE INDEX IF NOT EXISTS jobs_created ON jobs(created_at DESC);
                CREATE INDEX IF NOT EXISTS jobs_sha ON jobs(doc_sha256, pipeline_fingerprint);
                CREATE TABLE IF NOT EXISTS remote_transmissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at TEXT NOT NULL,
                    job_id TEXT,
                    provider TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    consent_reference TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def upsert_job(self, record: dict[str, Any]) -> None:
        values = {name: record.get(name) for name in _COLUMNS}
        if isinstance(values["engines"], list):
            values["engines"] = json.dumps(values["engines"])
        for flag in ("result_available", "documents_available"):
            values[flag] = int(bool(values[flag]))
        columns = ", ".join(_COLUMNS)
        placeholders = ", ".join(f":{name}" for name in _COLUMNS)
        updates = ", ".join(f"{name}=excluded.{name}" for name in _COLUMNS if name != "id")
        with self._lock:
            self._conn.execute(
                f"INSERT INTO jobs ({columns}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}",
                values,
            )

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        data["engines"] = json.loads(data["engines"]) if data.get("engines") else []
        data["result_available"] = bool(data["result_available"])
        data["documents_available"] = bool(data["documents_available"])
        return data

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row(row)

    def list_jobs(self, limit: int = 50, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
            total = self._conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        return [self._row(row) for row in rows], int(total)  # type: ignore[misc]

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cursor.rowcount > 0

    def find_cached(self, sha256: str, fingerprint: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM jobs WHERE doc_sha256 = ? AND pipeline_fingerprint = ? AND state = 'completed' "
                "AND result_available = 1 ORDER BY completed_at DESC LIMIT 1",
                (sha256, fingerprint),
            ).fetchone()
        return row["id"] if row else None

    def mark_interrupted(self, now: str) -> int:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE jobs SET state='failed', stage='failed', updated_at=?, completed_at=?, "
                "error_code='interrupted', error_message='A aplicação foi encerrada durante o processamento.' "
                "WHERE state IN ('queued', 'running')",
                (now, now),
            )
        return cursor.rowcount

    def terminal_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE state IN ('completed','partial','failed','cancelled')"
            ).fetchall()
        return [self._row(row) for row in rows]  # type: ignore[misc]

    def record_transmission(self, *, at: str, job_id: str | None, provider: str, purpose: str,
                            consent_reference: str) -> int:
        """Registra uma transmissão remota ANTES do envio (sem conteúdo documental)."""

        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO remote_transmissions(at, job_id, provider, purpose, consent_reference) VALUES (?, ?, ?, ?, ?)",
                (at, job_id, provider, purpose, consent_reference),
            )
        return int(cursor.lastrowid or 0)

    def remote_transmissions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM remote_transmissions ORDER BY at DESC").fetchall()
        return [dict(row) for row in rows]
