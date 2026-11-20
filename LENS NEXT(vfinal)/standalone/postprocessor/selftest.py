"""Autoteste do executável (sem rede e sem a chave real): `TATUAI_LENS_PostProcessor.exe --selftest`.

Verifica que o executável inicia, que a interface gráfica abre, que o módulo de revisão funciona de ponta a ponta com
uma API Groq SIMULADA, que o fallback mantém o texto original e que o cofre DPAPI funciona. Nunca lê nem exibe a chave.
"""

from __future__ import annotations

import json
import platform
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from lens_next.postprocess.llm import GroqConfig, GroqTextPostProcessor, GroqUnavailableError, HttpResponse
from lens_next.postprocess.llm.secret_store import dpapi_available, load_api_key, save_api_key

from . import APP_VERSION

SAMPLE = ("O reconhecimenlo da inteligêncla artificial melhora a educaçao.\n"
          "O valor de R$1.250,00 e a fórmula E=mc² não mudam em 2024.")


def _fake_transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> HttpResponse:
    payload = json.loads(body or b"{}")
    segments = json.loads(payload["messages"][1]["content"].split("Trechos (JSON):\n", 1)[1])
    fixes = {"reconhecimenlo": "reconhecimento", "inteligêncla": "inteligência", "educaçao": "educação",
             "2024": "2025", "R$1.250,00": "R$1.520,00"}
    items = [{"segment_id": s["segment_id"], "original": o, "corrected": c, "type": "character_confusion",
              "reason": "autoteste"} for s in segments for o, c in fixes.items() if o in s["text"]]
    content = json.dumps({"corrections": items}, ensure_ascii=False)
    data = {"model": "openai/gpt-oss-120b", "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    return HttpResponse(200, {}, json.dumps(data).encode("utf-8"))


def _offline_config() -> GroqConfig:
    return GroqConfig(api_key="selftest-offline-not-a-key-000000", key_source="env")


def check_gui() -> str:
    import tkinter as tk

    from .interface import PostProcessorWindow

    root = tk.Tk()
    root.withdraw()
    try:
        window = PostProcessorWindow(root, config_loader=_offline_config, transport=_fake_transport)
        window.input.insert("1.0", SAMPLE)
        window.analyze()
        outcome = GroqTextPostProcessor(_offline_config(), transport=_fake_transport).process(SAMPLE, language="pt")
        window.show_result(outcome)
        root.update_idletasks()
        shown = window.output.get("1.0", "end-1c")
        assert shown == outcome.final_text and window.tree.get_children(), "interface não exibiu o resultado"
        return f"interface criada (Tk {tk.TkVersion}) e resultado exibido"
    finally:
        root.destroy()


def check_pipeline() -> str:
    result = GroqTextPostProcessor(_offline_config(), transport=_fake_transport).process(SAMPLE, language="pt")
    assert result.raw_text == SAMPLE, "texto original alterado"
    assert result.correction_status == "applied" and result.accepted == 3, result.status_detail
    for kept in ("R$1.250,00", "E=mc²", "2024"):
        assert kept in result.final_text, f"conteúdo protegido alterado: {kept}"
    return f"{result.accepted} correções aceitas, {result.rejected} rejeitadas (número e valor protegidos)"


def check_fallback() -> str:
    def down(*args: Any, **kwargs: Any) -> HttpResponse:
        raise GroqUnavailableError("sem rede (simulado)")

    result = GroqTextPostProcessor(_offline_config(), transport=down, sleep=lambda s: None).process(SAMPLE, language="pt")
    assert result.correction_status == "unavailable" and result.final_text == SAMPLE
    return "API indisponível → texto original entregue"


def check_dpapi() -> str:
    if not dpapi_available():
        return "DPAPI indisponível neste sistema (não Windows)"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "probe.dpapi"
        dummy = "selftest-dummy-value-0123456789"
        save_api_key(dummy, path)
        assert dummy not in path.read_text(encoding="ascii"), "valor gravado em texto puro"
        assert load_api_key(path) == dummy
    return "cofre DPAPI cifra e decifra"


def check_config() -> str:
    config = GroqConfig.from_env()
    described = config.describe()
    assert "api_key" not in described
    return f"configuração lida (chave configurada: {config.key_configured}; origem: {config.key_source or '—'})"


def run_selftest(*, gui: bool = True) -> dict[str, Any]:
    checks: list[tuple[str, Callable[[], str]]] = [("config", check_config), ("pipeline", check_pipeline),
                                                   ("fallback", check_fallback), ("dpapi", check_dpapi)]
    if gui:
        checks.append(("gui", check_gui))
    report: dict[str, Any] = {"app_version": APP_VERSION, "python": platform.python_version(),
                              "frozen": bool(getattr(sys, "frozen", False)), "checks": {}}
    started = time.perf_counter()
    for name, check in checks:
        try:
            report["checks"][name] = {"ok": True, "detail": check()}
        except Exception as exc:  # noqa: BLE001
            report["checks"][name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}",
                                      "trace": traceback.format_exc(limit=3)}
    report["ok"] = all(item["ok"] for item in report["checks"].values())
    report["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return report


__all__ = ["run_selftest"]
