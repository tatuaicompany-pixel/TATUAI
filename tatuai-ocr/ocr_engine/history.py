from __future__ import annotations

"""Histórico em JSONL. Guarda o texto completo para reabrir e exportar depois.

Somente dados do próprio documento processado localmente. Nenhum envio externo.
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ocr_engine.subjects import classify, subject_of

LOCK = threading.Lock()
HISTORY_PATH = Path(__file__).resolve().parents[1] / "data" / "history.jsonl"
MAX_ITEMS = 200
PREVIEW_CHARS = 280


def _ensure() -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not HISTORY_PATH.exists():
        HISTORY_PATH.write_text("", encoding="utf-8")


def _read_all() -> List[Dict[str, Any]]:
    _ensure()
    items: List[Dict[str, Any]] = []
    for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return items


def _write_all(items: List[Dict[str, Any]]) -> None:
    _ensure()
    payload = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items[-MAX_ITEMS:])
    HISTORY_PATH.write_text(payload, encoding="utf-8")


def append_history(entry: Dict[str, Any]) -> Dict[str, Any]:
    text = entry.get("text") or ""
    record = {
        "id": datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "file_name": entry.get("file_name"),
        "text": text,
        "text_preview": text[:PREVIEW_CHARS],
        "character_count": entry.get("character_count", len(text)),
        "word_count": entry.get("word_count", len(text.split()) if text else 0),
        "quality_score": entry.get("quality_score"),
        "engine_confidence": entry.get("engine_confidence"),
        "confidence_type": entry.get("confidence_type", "heuristic"),
        "latency_ms": entry.get("latency_ms"),
        "variant": entry.get("variant"),
        "motors_used": entry.get("motors_used") or [],
        "variants_used": entry.get("variants_used") or [],
        "language": entry.get("language") or {},
        "page_count": entry.get("page_count", 1),
        "pages_total": entry.get("pages_total", entry.get("page_count", 1)),
        "pdf_truncated": bool(entry.get("pdf_truncated")),
        "cache_status": entry.get("cache_status", "MISS"),
        # Matéria escolar (Biologia, Química...): a interface agrupa o histórico em pastas por ela.
        "subject": entry.get("subject") or classify(text),
    }
    with LOCK:
        items = _read_all()
        items.append(record)
        _write_all(items)
    return record


def list_history(limit: int = 20) -> List[Dict[str, Any]]:
    """Lista sem o texto completo, para não trafegar megabytes na listagem."""
    with LOCK:
        items = _read_all()
    items.reverse()
    trimmed = []
    for item in items[:limit]:
        entry = {key: value for key, value in item.items() if key != "text"}
        entry["has_text"] = bool(item.get("text"))
        entry["subject"] = subject_of(item)  # registros de antes da 5.4.2 são classificados na hora
        trimmed.append(entry)
    return trimmed


def get_history(entry_id: str) -> Optional[Dict[str, Any]]:
    with LOCK:
        items = _read_all()
    for item in items:
        if str(item.get("id")) == str(entry_id):
            return {**item, "subject": subject_of(item)}
    return None


def delete_history(entry_id: str) -> bool:
    with LOCK:
        items = _read_all()
        remaining = [item for item in items if str(item.get("id")) != str(entry_id)]
        if len(remaining) == len(items):
            return False
        _write_all(remaining)
    return True


def clear_history() -> int:
    with LOCK:
        items = _read_all()
        _write_all([])
    return len(items)
