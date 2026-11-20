"""API contract with EduTrack (real app, in-memory DB) and a fake Groq transport."""
import json
import time
import uuid

from sqlalchemy import func, select

from app.models import LearningEvent, Lecture, Transcript, TranscriptSegment
from conftest import KEY, headers, stt, wav_bytes
from tatu_whisper import api as tw_api
from tatu_whisper.config import read_env

W = "/api/v1/whisper"
LONG_1 = ("Hoje vamos estudar funções. Uma função é uma relação entre dois conjuntos, onde cada elemento do "
          "primeiro conjunto corresponde a exatamente um elemento do segundo conjunto. Vamos ver exemplos de "
          "função afim, que tem a forma f de x igual a a x mais b, e o gráfico é uma reta no plano cartesiano.")


def chunk(client, h, sid, seq, start, end, overlap=0, voiced=3000):
    return client.post(f"{W}/sessions/{sid}/chunks", headers=h | {"Content-Type": "audio/wav"},
                       params={"seq": seq, "start_ms": start, "end_ms": end, "overlap_ms": overlap,
                               "voiced_ms": voiced}, content=wav_bytes(1.0))


def wait_for(client, h, sid, pred, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = client.get(f"{W}/sessions/{sid}", headers=h).json()
        if pred(state):
            return state
        time.sleep(0.05)
    raise AssertionError(f"condition not met; last state: {state}")


def test_health_is_public_and_status_reports_not_configured(client, users):
    assert client.get(f"{W}/health").json()["module"] == "tatu_whisper"
    s = client.get(f"{W}/status", headers=headers(client, "student")).json()
    assert s["groq"]["state"] == "not_configured" and s["groq"]["key_masked"] == ""
    assert s["correction_level"] == 2 and s["stt_model"] == "whisper-large-v3-turbo"
    assert s["llm_model"] == "qwen/qwen3.8-27b"


def test_key_save_validates_for_real_and_never_returns_the_key(client, users, fake, env):
    h = headers(client, "teacher")
    assert client.put(f"{W}/settings/key", headers=h, json={"api_key": "chave-errada-123"}).status_code == 422
    assert client.put(f"{W}/settings/key", headers=headers(client, "student"), json={"api_key": KEY}).status_code == 403

    r = client.put(f"{W}/settings/key", headers=h, json={"api_key": KEY})
    assert r.status_code == 200, r.text
    assert KEY not in r.text and r.json()["groq"]["key_masked"].startswith("gsk_")
    assert r.json()["groq"]["state"] == "connected"
    assert read_env()["GROQ_API_KEY"] == KEY

    # a key rejected by Groq does not replace the valid one
    r = client.put(f"{W}/settings/key", headers=h, json={"api_key": "gsk_" + "Z" * 40})
    assert r.status_code == 400 and r.json()["kind"] == "invalid_key"
    assert read_env()["GROQ_API_KEY"] == KEY
    # nor does a key that cannot be verified because Groq is down
    fake.down = True
    r = client.put(f"{W}/settings/key", headers=h, json={"api_key": "gsk_" + "Y" * 40})
    assert r.status_code == 503 and read_env()["GROQ_API_KEY"] == KEY
    assert KEY not in client.get(f"{W}/status", headers=h).text


def test_connection_test_states(client, users, fake):
    h = headers(client, "admin")
    client.put(f"{W}/settings/key", headers=h, json={"api_key": KEY})
    assert client.post(f"{W}/settings/test", headers=h).json()["groq"]["state"] == "connected"
    assert "/chat/completions" in fake.calls  # the LLM really answered
    fake.models.discard("qwen/qwen3.8-27b")
    s = client.post(f"{W}/settings/test", headers=h).json()["groq"]
    assert s["state"] == "model_unavailable" and "qwen/qwen3.8-27b" in s["message"]
    fake.down = True
    assert client.post(f"{W}/settings/test", headers=h).json()["groq"]["state"] == "unavailable"
    fake.valid_keys = set()
    fake.down = False
    assert client.post(f"{W}/settings/test", headers=h).json()["groq"]["state"] == "invalid_key"


def test_settings_persist_level_and_model(client, users):
    h = headers(client, "teacher")
    r = client.put(f"{W}/settings", headers=h, json={"correction_level": 3, "stt_model": "whisper-large-v3",
                                                      "auto_review": False})
    assert r.json()["correction_level"] == 3 and r.json()["stt_model"] == "whisper-large-v3"
    assert read_env()["TATU_WHISPER_AUTO_REVIEW"] == "0"
    assert client.put(f"{W}/settings", headers=h, json={"correction_level": 5}).status_code == 422


def _setup_session(client, fake, role="teacher"):
    h = headers(client, role)
    client.put(f"{W}/settings/key", headers=headers(client, "teacher"), json={"api_key": KEY})
    sid = str(uuid.uuid4())
    assert client.post(f"{W}/sessions", headers=h, json={"session_id": sid}).status_code == 200
    return h, sid


def test_continuous_captions_with_overlap_dedup_and_hallucination_filter(client, users, fake):
    h, sid = _setup_session(client, fake)
    fake.transcripts = [
        stt((0.0, 6.2, " As funções são relações entre dois conjuntos")),
        # forced cut with 800 ms overlap: the start repeats words already shown
        stt((0.0, 7.0, " dois conjuntos, onde cada elemento corresponde a um elemento.")),
        stt((0.0, 0.8, " Obrigado.", {"no_speech_prob": 0.7, "avg_logprob": -1.2})),
        stt((0.0, 4.0, " onde cada elemento corresponde a um elemento.")),  # duplicated decode
    ]
    r1 = chunk(client, h, sid, 0, 0, 6200)
    assert [s["raw"] for s in r1.json()["segments"]] == ["As funções são relações entre dois conjuntos"]
    r2 = chunk(client, h, sid, 1, 5400, 12400, overlap=800)
    assert [s["raw"] for s in r2.json()["segments"]] == ["onde cada elemento corresponde a um elemento."]
    assert r2.json()["segments"][0]["start_ms"] >= 6200  # timestamps stay ordered
    assert chunk(client, h, sid, 2, 13000, 13800, voiced=500).json()["segments"] == []
    assert chunk(client, h, sid, 3, 14000, 18000).json()["segments"] == []
    assert chunk(client, h, sid, 3, 14000, 18000).json()["segments"] == []  # retried seq is ignored
    state = client.get(f"{W}/sessions/{sid}", headers=h).json()
    assert [s["id"] for s in state["segments"]] == [1, 2]


def test_language_is_detected_and_locked(client, users, fake):
    h, sid = _setup_session(client, fake)
    fake.transcripts = [stt((0, 3, f" frase número {i}")) for i in range(4)]
    for i in range(4):
        chunk(client, h, sid, i, i * 4000, i * 4000 + 3000)
    assert client.get(f"{W}/sessions/{sid}", headers=h).json()["language"] == "pt"
    last = [r for r in fake.requests if r.url.path.endswith("/audio/transcriptions")][-1]
    assert b'name="language"\r\n\r\npt' in last.content  # 4th chunk sent with the locked language


def test_classification_and_correction_run_in_background_without_blocking(client, users, fake):
    h, sid = _setup_session(client, fake)
    fake.transcripts = [stt((0, 9, " " + LONG_1)), stt((0, 4, " a mitocondria e a usina de energia da celula"))]
    t0 = time.perf_counter()
    r = chunk(client, h, sid, 0, 0, 9000)
    assert r.status_code == 200 and time.perf_counter() - t0 < 2
    state = wait_for(client, h, sid, lambda s: s["classification"] is not None)
    c = state["classification"]
    assert c["subject"] == "Matemática" and c["topic"] == "Funções" and c["confidence"] == 0.93

    fake.corrections = {2: {"id": 2, "text": "A mitocôndria é a usina de energia da célula.", "confidence": 0.95,
                            "uncertain": []}}
    chunk(client, h, sid, 1, 9500, 13500)
    final = client.post(f"{W}/sessions/{sid}/finish", headers=h).json()
    segs = {s["id"]: s for s in final["segments"]}
    assert segs[2]["review"] == "corrected" and segs[2]["corrected"].startswith("A mitocôndria")
    assert segs[2]["raw"] == "a mitocondria e a usina de energia da celula"  # original preserved
    assert {"from": "a mitocondria e", "to": "A mitocôndria é"} in segs[2]["changes"]
    assert segs[1]["review"] == "unchanged" and segs[1]["corrected"] is None
    # the correction prompt carried the lecture context from the classification
    review_req = [r for r in fake.requests if b"revisao_legendas" in r.content][-1]
    assert "Assunto: Funções" in json.loads(review_req.content)["messages"][0]["content"]


def test_llm_failure_keeps_captions_flowing(client, users, fake):
    h, sid = _setup_session(client, fake)
    fake.chat_down = True
    fake.transcripts = [stt((0, 9, " " + LONG_1)), stt((0, 3, " segunda frase da aula"))]
    chunk(client, h, sid, 0, 0, 9000)
    state = wait_for(client, h, sid, lambda s: s["llm"]["state"] == "error")
    assert state["llm"]["error"]
    r = chunk(client, h, sid, 1, 9500, 12500)
    assert r.status_code == 200 and r.json()["segments"][0]["raw"] == "segunda frase da aula"


def test_whisper_outage_returns_retryable_error(client, users, fake):
    h, sid = _setup_session(client, fake)
    fake.down = True
    r = chunk(client, h, sid, 0, 0, 3000)
    assert r.status_code == 503 and r.json()["kind"] == "unavailable"
    fake.down = False
    fake.transcripts = [stt((0, 3, " voltou a funcionar"))]
    assert chunk(client, h, sid, 0, 0, 3000).json()["segments"][0]["raw"] == "voltou a funcionar"


def test_invalid_audio_rejected(client, users, fake):
    h, sid = _setup_session(client, fake)
    r = client.post(f"{W}/sessions/{sid}/chunks", headers=h, params={"seq": 0, "start_ms": 0, "end_ms": 10},
                    content=b"not a wav")
    assert r.status_code == 400 and r.json()["kind"] == "bad_audio"


def test_one_active_session_per_user_and_restore_after_restart(client, users, fake):
    h, sid = _setup_session(client, fake)
    other = str(uuid.uuid4())
    r = client.post(f"{W}/sessions", headers=h, json={"session_id": other})
    assert r.status_code == 409 and r.headers["X-Active-Session"] == sid
    assert client.post(f"{W}/sessions", headers=headers(client, "student"),
                       json={"session_id": sid}).status_code == 403
    assert client.post(f"{W}/sessions", headers=h, json={"session_id": other, "force": True}).status_code == 200

    # a tab closed without "Finalizar" stops polling: after ALIVE_S its session no longer blocks a new one
    tw_api.registry.sessions[other].seen -= 60
    third = str(uuid.uuid4())
    assert client.post(f"{W}/sessions", headers=h, json={"session_id": third}).status_code == 200
    assert tw_api.registry.sessions[other].status == "finished"

    tw_api.registry.sessions.clear()  # server restart
    assert client.get(f"{W}/sessions/{other}", headers=h).status_code == 404
    restore = [{"id": 1, "start_ms": 0, "end_ms": 3000, "raw": "texto salvo no cliente", "review": "unchanged"}]
    r = client.post(f"{W}/sessions", headers=h, json={"session_id": other, "restore": restore})
    assert [s["raw"] for s in r.json()["segments"]] == ["texto salvo no cliente"]


def test_save_to_edutrack_is_idempotent_and_searchable(client, users, fake, db_factory):
    h, sid = _setup_session(client, fake)
    fake.transcripts = [stt((0, 9, " " + LONG_1)), stt((0, 4, " a mitocondria e a usina de energia da celula"))]
    fake.corrections = {2: {"id": 2, "text": "A mitocôndria é a usina de energia da célula.", "confidence": 0.95,
                            "uncertain": []}}
    chunk(client, h, sid, 0, 0, 9000)
    wait_for(client, h, sid, lambda s: s["classification"] is not None)
    r = client.post(f"{W}/sessions/{sid}/save", headers=h, json={})  # autosave during the class
    assert r.status_code == 200 and r.json()["subject"] == "Matemática"
    chunk(client, h, sid, 1, 9500, 13500)
    client.post(f"{W}/sessions/{sid}/finish", headers=h)
    r2 = client.post(f"{W}/sessions/{sid}/save", headers=h, json={"final": True})
    assert r2.json()["lecture_id"] == r.json()["lecture_id"]

    db = db_factory()
    assert db.scalar(select(func.count()).select_from(Lecture)) == 1
    assert db.scalar(select(func.count()).select_from(LearningEvent)) == 1
    assert db.scalar(select(func.count()).select_from(Transcript)) == 2
    assert db.scalar(select(func.count()).select_from(TranscriptSegment)) == 4
    lecture = db.scalar(select(Lecture))
    assert lecture.title == "Funções" and lecture.transcription_status == "completed"
    assert lecture.audio_storage_key is None
    db.close()

    items = client.get(f"{W}/library", headers=h).json()
    assert len(items) == 1 and items[0]["subject"] == "Matemática" and items[0]["keywords"]
    assert client.get(f"{W}/library", headers=h, params={"q": "conjunto"}).json()
    assert client.get(f"{W}/library", headers=h, params={"q": "MITOCÔNDRIA"}).json()  # transcript text, accents
    assert client.get(f"{W}/library", headers=h, params={"q": "fotossíntese"}).json() == []
    detail = client.get(f"{W}/library/{items[0]['lecture_id']}", headers=h).json()
    assert detail["transcripts"]["raw"][1]["text"] == "a mitocondria e a usina de energia da celula"
    assert detail["transcripts"]["corrected"][1]["text"].startswith("A mitocôndria")
    assert detail["formulas"] == ["f(x) = ax + b"] and detail["review"]["2"]["state"] == "corrected"
    # other users cannot see it
    assert client.get(f"{W}/library", headers=headers(client, "student")).json() == []
    assert client.get(f"{W}/library/{items[0]['lecture_id']}", headers=headers(client, "student")).status_code == 404


def test_lab_session_overrides_and_telemetry(client, users, fake):
    from tatu_whisper import telemetry
    telemetry.clear()
    h = headers(client, "teacher")
    client.put(f"{W}/settings/key", headers=h, json={"api_key": KEY})
    sid = str(uuid.uuid4())
    lab = {"stt_model": "whisper-large-v3", "language": "pt", "prompt": False, "auto_review": False}
    assert client.post(f"{W}/sessions", headers=headers(client, "student"),
                       json={"session_id": str(uuid.uuid4()), "lab": lab}).status_code == 403
    assert client.post(f"{W}/sessions", headers=h, json={"session_id": sid, "lab": lab}).status_code == 200
    fake.transcripts = [stt((0, 3, " primeira frase")), stt((0, 3, " segunda frase"))]
    r = chunk(client, h, sid, 0, 0, 3000)
    assert r.json()["timing"]["server_ms"] >= r.json()["timing"]["groq_ms"] >= 0
    assert r.json()["segments"][0]["review"] == "skipped"  # auto_review off for this session only
    chunk(client, h, sid, 1, 3500, 6500)
    req = [q for q in fake.requests if q.url.path.endswith("/audio/transcriptions")][-1].content
    assert b"whisper-large-v3\r\n" in req and b'name="language"\r\n\r\npt' in req
    assert b'name="prompt"' not in req  # context prompt disabled by the lab override
    assert read_env().get("TATU_WHISPER_STT_MODEL") is None  # saved settings untouched
    t = client.get(f"{W}/telemetry", headers=h).json()
    assert t["stages"]["chunk"]["n"] == 2 and t["stages"]["groq_stt"]["p95"] is not None
    assert client.get(f"{W}/telemetry", headers=headers(client, "student")).status_code == 403


def test_percentiles_nearest_rank():
    from tatu_whisper.telemetry import percentile, summarize
    v = list(range(1, 101))
    assert (percentile(v, 50), percentile(v, 95), percentile(v, 99)) == (50, 95, 99)
    assert percentile([7], 99) == 7 and percentile([], 50) is None
    assert summarize([1, 2, 3])["mean"] == 2.0


def test_unidentified_subject_requires_choice(client, users, fake):
    h, sid = _setup_session(client, fake, role="student")
    fake.classification = fake.classification | {"subject": "Tecnologia", "topic": "Redes"}
    fake.transcripts = [stt((0, 9, " " + LONG_1))]
    chunk(client, h, sid, 0, 0, 9000)
    wait_for(client, h, sid, lambda s: s["classification"] is not None)
    r = client.post(f"{W}/sessions/{sid}/save", headers=h, json={})
    assert r.status_code == 422 and r.json()["kind"] == "subject_required"
    subjects = client.get("/api/v1/subjects", headers=h).json()
    bio = next(s["id"] for s in subjects if s["name"] == "Biologia")
    r = client.post(f"{W}/sessions/{sid}/save", headers=h, json={"subject_id": bio})
    assert r.status_code == 200 and r.json()["subject"] == "Biologia"
