"""Fixtures de teste.

`ScriptedEngine` é um dublê de teste (existe somente em tests/) para validar orquestração, contratos e
API de forma determinística. O motor real é exercitado em test_engine_real.py.
"""

from __future__ import annotations

import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from lens_next.api import create_app
from lens_next.paths import RuntimePaths
from lens_next.recognition import EngineInfo, EngineRegistry, RawLine, RecognitionEngine
from lens_next.services import build_services
from lens_next.system.hardware import HardwareInfo

CLIENT_HEADERS = {"X-Lens-Request": "1"}


class ScriptedEngine(RecognitionEngine):
    def __init__(self, lines_per_page: list[list[tuple[str, float, tuple[float, float, float, float]]]] | None = None,
                 fail_pages: set[int] | None = None, delay: float = 0.0):
        self.info = EngineInfo(
            id="scripted-test-engine", name="Motor de teste", version="test/1", capability="printed_ocr",
            maturity="provisional", license="n/a", model_ids=("none",), languages=("pt",), devices=("cpu",),
            memory_estimate_mb=1,
        )
        self.lines_per_page = lines_per_page or [[
            ("Relatório anual de atividades", 0.98, (20, 20, 400, 50)),
            ("A instituição concluiu o projeto em março.", 0.95, (20, 60, 500, 90)),
            ("O resultado foi apresentado à comunidade.", 0.62, (20, 150, 520, 180)),
        ]]
        self.fail_pages = fail_pages or set()
        self.delay = delay
        self.calls = 0
        self._loaded = False

    def installed(self):
        return True, "dublê de teste"

    @property
    def loaded(self):
        return self._loaded

    def load(self, device):
        self._loaded = True

    def unload(self):
        self._loaded = False

    def recognize(self, image):
        page = self.calls
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if page in self.fail_pages:
            raise RuntimeError("falha simulada")
        spec = self.lines_per_page[min(page, len(self.lines_per_page) - 1)]
        return [RawLine(text, conf, ((x0, y0), (x1, y0), (x1, y1), (x0, y1))) for text, conf, (x0, y0, x1, y1) in spec]


HARDWARE = HardwareInfo(cpu_name="test-cpu", logical_cores=4, ram_total_mb=16000, os="test", python="3.12",
                        gpus=[], onnx_providers=["CPUExecutionProvider"])


def text_image(lines: list[str], size=(1200, 400), font_size=36) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()
    for index, line in enumerate(lines):
        draw.text((30, 30 + index * (font_size + 30)), line, fill="black", font=font)
    return image


def encode(image: Image.Image, fmt: str, **kwargs) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


def pdf_bytes(pages: int) -> bytes:
    images = [text_image([f"Página {i + 1}"]) for i in range(pages)]
    buffer = io.BytesIO()
    images[0].save(buffer, format="PDF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


@pytest.fixture
def paths(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths(tmp_path / "home")
    runtime.ensure()
    return runtime


@pytest.fixture
def engine() -> ScriptedEngine:
    return ScriptedEngine()


@pytest.fixture
def services(paths, engine):
    return build_services(paths, registry=EngineRegistry([engine]), hardware=HARDWARE)


@pytest.fixture
def client(services):
    app = create_app(services, allowed_hosts={"testserver"})
    with TestClient(app, headers=CLIENT_HEADERS) as test_client:
        test_client.services = services  # type: ignore[attr-defined]
        yield test_client


def upload(client: TestClient, data: bytes, name: str = "documento.png", source: str = "upload", headers=None):
    return client.post("/api/v1/jobs", files={"file": (name, data, "application/octet-stream")},
                       data={"source": source}, headers=headers or {})


def wait_terminal(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["state"] in ("completed", "partial", "failed", "cancelled"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"tarefa {job_id} não terminou em {timeout}s")
