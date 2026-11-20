"""In-memory server telemetry: one record per stage execution, summarized as percentiles.

Stages: chunk (total server time per audio chunk), groq_stt (Whisper call), classify, correct, save.
Bounded ring (no growth over long lectures); nothing here is persisted or contains text/audio.
"""
from __future__ import annotations

import math
import time
from collections import deque

_RING: deque = deque(maxlen=5000)


def record(stage: str, ms: float, ok: bool = True, **extra) -> None:
    _RING.append({"stage": stage, "ms": round(ms, 1), "ok": ok, "at": time.time(), **extra})


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (no interpolation): the value at rank ceil(p/100 * n)."""
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {"n": len(values), "mean": round(sum(values) / len(values), 1), "max": max(values),
            **{f"p{p}": percentile(values, p) for p in (50, 90, 95, 99)}}


def summary(since: float = 0.0) -> dict:
    rows = [r for r in _RING if r["at"] >= since]
    out = {}
    for stage in sorted({r["stage"] for r in rows}):
        rs = [r for r in rows if r["stage"] == stage]
        out[stage] = summarize([r["ms"] for r in rs if r["ok"]]) | {
            "failures": sum(not r["ok"] for r in rs),
            "failure_rate": round(sum(not r["ok"] for r in rs) / len(rs), 3)}
    return out


def clear() -> None:
    _RING.clear()
