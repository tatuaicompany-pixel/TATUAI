"""/api/v1/whisper/metrics: só números (latência e confiança) para o canto de métricas do TATUAI, sem texto."""
import json

from tatu_whisper import api as tw_api
from tatu_whisper import telemetry
from tatu_whisper.sessions import Registry, Segment


def test_metrics_snapshot_aggregates_without_any_text():
    reg = Registry()
    sess = reg.open("11111111-1111-1111-1111-111111111111", user_id=1, force=True, restore=None)
    sess.segments = [
        Segment(1, 0, 1000, "texto secreto da aula", review="corrected", confidence=0.9),
        Segment(2, 1000, 2000, "outro trecho", review="uncertain", confidence=0.5),
        Segment(3, 2000, 3000, "ainda não revisado"),
    ]
    sess.stt = {"chunks": 2, "last_latency_s": 1.2, "model": "whisper-large-v3-turbo"}
    telemetry.clear()
    telemetry.record("groq_stt", 1200.0)
    telemetry.record("groq_stt", 800.0)
    telemetry.record("chunk", 1500.0)

    m = tw_api.metrics_snapshot(reg)

    assert (m["segments"], m["reviewed"], m["uncertain"]) == (3, 2, 1)
    assert m["confidence_mean"] == 0.7
    assert m["last_stt_ms"] == 1200.0
    assert m["stt_ms"]["n"] == 2 and m["stt_ms"]["p50"] == 800.0
    assert m["chunk_ms"]["p50"] == 1500.0
    assert m["active_sessions"] == 1
    dump = json.dumps(m)
    assert "secreto" not in dump and "trecho" not in dump


def test_metrics_empty_when_nothing_happened():
    telemetry.clear()
    m = tw_api.metrics_snapshot(Registry())
    assert m["segments"] == 0 and m["confidence_mean"] is None and m["last_stt_ms"] is None
    assert m["stt_ms"] == {"n": 0}


def test_metrics_endpoint_needs_no_login(client):
    r = client.get("/api/v1/whisper/metrics")
    assert r.status_code == 200
    assert {"stt_ms", "segments", "confidence_mean"} <= set(r.json())
