"""Test harness: real EduTrack app (in-memory SQLite) + a fake Groq transport implementing the REST contract.

Run from the EduTrack backend venv:  python -m pytest <Tatu_Whisper>/backend/tests
EduTrack is located via TATU_EDUTRACK_BACKEND or as the sibling folder `EduTrack/backend`.
"""
import io
import json
import os
import sys
import wave
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve()
TW_BACKEND = HERE.parents[1]
EDUTRACK_BACKEND = Path(os.environ.get("TATU_EDUTRACK_BACKEND") or TW_BACKEND.parents[1] / "EduTrack" / "backend")
for p in (str(TW_BACKEND), str(EDUTRACK_BACKEND)):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base, Subject, User  # noqa: E402
from tatu_whisper import api as tw_api  # noqa: E402
from tatu_whisper.groq_client import GroqClient  # noqa: E402

KEY = "gsk_" + "A1b2C3d4" * 6


def wav_bytes(seconds: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x01\x00" * int(16000 * seconds))
    return buf.getvalue()


class FakeGroq:
    """Scriptable Groq: transcriptions pop from a queue; chat answers depend on the schema name."""

    def __init__(self):
        self.valid_keys = {KEY}
        self.models = {"whisper-large-v3-turbo", "whisper-large-v3", "qwen/qwen3.8-27b"}
        self.transcripts: list = []
        self.classification = {
            "subject": "Matemática", "knowledge_area": "Matemática", "topic": "Funções",
            "subtopics": ["Função afim"], "concepts": ["domínio"], "keywords": ["função", "conjunto"],
            "definitions": [{"term": "função", "definition": "relação entre dois conjuntos"}],
            "formulas": ["f(x) = ax + b"], "names": [], "summary": "Introdução às funções.", "confidence": 0.93,
            "classification_status": "classified"}
        self.corrections: dict[int, dict] = {}
        self.down = False
        self.chat_down = False
        self.calls: list[str] = []
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.split("/openai/v1")[-1]
        self.calls.append(path)
        if self.down:
            return httpx.Response(503, json={"error": {"message": "service unavailable"}})
        if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.valid_keys:
            return httpx.Response(401, json={"error": {"message": "Invalid API Key"}})
        if path == "/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in sorted(self.models)]})
        if path == "/audio/transcriptions":
            return httpx.Response(200, json=self.transcripts.pop(0))
        if path == "/chat/completions":
            if self.chat_down:
                return httpx.Response(500, json={"error": {"message": "boom"}})
            body = json.loads(request.content)
            name = body["response_format"].get("json_schema", {}).get("name")
            if name == "classificacao_pedagogica":
                content = self.classification
            elif name == "revisao_legendas":
                content = {"corrections": list(self.corrections.values())}
            else:
                content = {"ok": True}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})
        return httpx.Response(404, json={"error": {"message": "not found"}})


def stt(*segments, language="Portuguese"):
    """Build a verbose_json response from (start, end, text[, extras]) tuples."""
    segs = [{"id": i, "start": s[0], "end": s[1], "text": s[2], "avg_logprob": -0.2, "no_speech_prob": 0.01,
             "compression_ratio": 1.2, **(s[3] if len(s) > 3 else {})} for i, s in enumerate(segments)]
    return {"text": " ".join(s[2] for s in segments), "language": language, "segments": segs}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TATU_WHISPER_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    for k in list(os.environ):
        if k.startswith("TATU_WHISPER_") and k != "TATU_WHISPER_ENV_FILE":
            monkeypatch.delenv(k, raising=False)
    return tmp_path / ".env"


@pytest.fixture()
def fake(env, monkeypatch):
    f = FakeGroq()
    monkeypatch.setattr(tw_api, "groq", GroqClient(transport=httpx.MockTransport(f.handler)))
    monkeypatch.setattr(tw_api, "registry", tw_api.Registry())
    return f


@pytest.fixture()
def db_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autocommit=False, autoflush=False)
    engine.dispose()


@pytest.fixture()
def client(fake, db_factory):
    app = create_app()

    def override():
        s = db_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def users(db_factory):
    s = db_factory()
    out = {}
    for role in ("teacher", "student", "admin"):
        u = User(display_name=role, email=f"{role}@t.com", password_hash=hash_password("password123"), role=role,
                 account_status="active")
        s.add(u)
        out[role] = u
    for name in ("Matemática", "Português", "Biologia"):
        s.add(Subject(name=name, description="", knowledge_area="x", is_active=True))
    s.commit()
    s.close()
    return out


def headers(client, role):
    r = client.post("/api/v1/auth/login", json={"email": f"{role}@t.com", "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
