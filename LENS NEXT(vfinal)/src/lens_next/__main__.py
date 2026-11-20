"""Linha de comando: `serve --port N`, `check` e `models status|verify|install`.

O inicializador oficial (launcher/Start-LensNext.ps1) usa `check`, `models install` (verifica a integridade dos
pesos e baixa só o que faltar) e `serve`; o usuário não precisa de terminal.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import sys
import threading
import time
from pathlib import Path

from . import __version__
from .paths import FRONTEND_DIR, RuntimePaths, default_models_dir, default_runtime_home
from .system.interpreter import interpreter_problems, interpreter_report, module_outside_venv

ESSENTIAL_MODULES = ("fastapi", "uvicorn", "multipart", "PIL", "numpy", "pypdfium2", "rapidocr", "onnxruntime", "docx",
                     "psutil", "cv2", "pyclipper", "yaml")


def unsupported_python() -> str | None:
    """Mensagem de erro quando o interpretador não é o runtime oficial (3.12.10 do venv oficial); None se estiver certo.

    Regra: docs/engineering/python-runtime.md. Antes só a versão 3.12 era conferida; o servidor chegou a subir com o
    Python 3.14 do sistema e com venvs temporários.
    """

    problems = interpreter_problems()
    return " | ".join(problems) if problems else None


def _redirect_std_streams(paths: RuntimePaths) -> None:
    """Sob pythonw.exe não há console: erros fatais vão para logs/stderr.log."""

    if sys.stderr is None or sys.stdout is None:
        stream = open(paths.logs / "stderr.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stderr = sys.stderr or stream
        sys.stdout = sys.stdout or stream


def cmd_check(args: argparse.Namespace) -> int:
    report: dict[str, object] = {"version": __version__, "python": sys.version.split()[0], "executable": sys.executable,
                                 "interpreter": interpreter_report()}
    problems: list[str] = list(interpreter_problems())
    modules = {}
    for name in ESSENTIAL_MODULES:
        try:
            module = importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001
            modules[name] = f"erro: {type(exc).__name__}"
            problems.append(f"Dependência ausente ou quebrada: {name}")
            continue
        outside = module_outside_venv(module)
        if outside:
            modules[name] = f"fora do venv: {outside}"
            problems.append(f"Dependência carregada de fora do venv oficial: {name} ({outside})")
        else:
            modules[name] = "ok"
    report["modules"] = modules
    if not (FRONTEND_DIR / "index.html").is_file():
        problems.append("Interface (frontend/index.html) não encontrada.")
    try:
        from .recognition import build_default_registry

        engines = {}
        for engine in build_default_registry(_models_dir(args)).all():
            installed, detail = engine.installed()
            engines[engine.info.id] = {"installed": installed, "detail": detail}
        report["printed_ocr_engines"] = engines
        if not any(entry["installed"] for entry in engines.values()):
            problems.append("Nenhum motor de OCR impresso disponível.")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"Falha ao verificar os motores de OCR: {type(exc).__name__}")
    paths = RuntimePaths(Path(args.home) if args.home else default_runtime_home())
    try:
        paths.ensure()
        probe = paths.run / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        problems.append(f"Sem permissão de escrita em {paths.home}: {exc}")
    report["runtime_home"] = str(paths.home)
    report["problems"] = problems
    report["ok"] = not problems
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not problems else 1


def _models_dir(args: argparse.Namespace) -> Path:
    return Path(args.models) if getattr(args, "models", None) else default_models_dir()


def cmd_models(args: argparse.Namespace) -> int:
    from .recognition.ppocrv5.manifest import MODELS
    from .recognition.ppocrv5.store import ModelStore

    store = ModelStore(_models_dir(args))
    report: dict[str, object] = {"models_dir": str(store.root)}
    if args.action == "install":
        try:
            downloaded = store.install(on_progress=lambda model_id, status: print(
                json.dumps({"model": model_id, "status": status}, ensure_ascii=False), flush=True))
        except Exception as exc:  # noqa: BLE001 - relatado ao lançador como falha legível
            report.update(ok=False, error=f"{type(exc).__name__}: {exc}")
            print(json.dumps(report, ensure_ascii=False))
            return 1
        report["downloaded"] = downloaded
    statuses = [store.verify(model_id) if args.action in ("verify", "install") else store.quick_status(model_id)
                for model_id in MODELS]
    report["models"] = {status.model_id: {"present": status.present, "verified": status.verified,
                                          "detail": status.detail} for status in statuses}
    report["ok"] = all(status.present and status.verified is not False for status in statuses)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .api import create_app
    from .logging_setup import configure_logging
    from .services import build_services
    from .system.runtime import remove_run_file, write_run_file

    paths = RuntimePaths(Path(args.home) if args.home else default_runtime_home())
    paths.ensure()
    _redirect_std_streams(paths)
    logger = configure_logging(paths.logs)
    python_problem = unsupported_python()
    if python_problem:
        # Sem esta verificação o servidor subia com qualquer Python (ex.: 3.14 do sistema) e dependências não
        # validadas, sem passar pelo inicializador. Recusar é mais seguro que produzir resultados não reproduzíveis.
        logger.error("inicialização recusada: %s", python_problem)
        print(python_problem, file=sys.stderr)
        return 2
    for name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers = [h for h in logger.handlers]
        uv_logger.setLevel(logging.WARNING)
        uv_logger.propagate = False

    services = build_services(paths, models_dir=_models_dir(args))
    services.runtime.port = args.port
    app = create_app(services)
    config = uvicorn.Config(app, host="127.0.0.1", port=args.port, log_config=None, access_log=False,
                            lifespan="on", timeout_graceful_shutdown=10)
    server = uvicorn.Server(config)
    services.runtime.set_shutdown_callback(lambda: setattr(server, "should_exit", True))

    def announce() -> None:
        while not server.started and not server.should_exit:
            time.sleep(0.05)
        if server.started:
            write_run_file(paths.run_file, runtime=services.runtime, port=args.port)
            logger.info("LENS NEXT %s ouvindo em http://127.0.0.1:%d (instância %s)",
                        __version__, args.port, services.runtime.instance_id)

    threading.Thread(target=announce, name="lens-announce", daemon=True).start()
    try:
        server.run()
    finally:
        remove_run_file(paths.run_file, instance_id=services.runtime.instance_id)
        services.store.close()
        logger.info("LENS NEXT encerrado (%s)", services.runtime.shutdown_reason or "sinal do sistema")
    return 0 if server.started else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lens_next", description="TATU'AI LENS NEXT")
    parser.add_argument("--home", help="pasta de dados de execução (padrão: %%USERPROFILE%%\\.tatuai\\lens-next)")
    parser.add_argument("--models", help="pasta dos pesos dos modelos (padrão: <home padrão>\\models ou LENS_NEXT_MODELS)")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="inicia o servidor local")
    serve.add_argument("--port", type=int, default=8765)
    serve.set_defaults(func=cmd_serve)
    check = sub.add_parser("check", help="verifica ambiente e dependências essenciais")
    check.set_defaults(func=cmd_check)
    models = sub.add_parser("models", help="pesos PP-OCRv5: status (rápido), verify (SHA256) ou install (baixa o que faltar)")
    models.add_argument("action", choices=("status", "verify", "install"))
    models.set_defaults(func=cmd_models)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
