"""Ponto de entrada do TATUAI LENS PostProcessor (código-fonte ou executável PyInstaller).

    TATUAI_LENS_PostProcessor.exe                      abre a interface
    TATUAI_LENS_PostProcessor.exe --selftest --selftest-out C:\\caminho\\selftest.json
    TATUAI_LENS_PostProcessor.exe --version

Logs técnicos (sem texto e sem a chave): %USERPROFILE%\\.tatuai\\lens-next\\logs\\postprocessor.log
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):  # execução pelo código-fonte: src/ e standalone/ no caminho
    _ROOT = Path(__file__).resolve().parents[2]
    for _entry in (_ROOT / "src", _ROOT / "standalone"):
        if str(_entry) not in sys.path:
            sys.path.insert(0, str(_entry))

from lens_next.paths import default_runtime_home  # noqa: E402
from postprocessor import APP_TITLE, APP_VERSION  # noqa: E402


def setup_logging() -> Path | None:
    try:
        folder = default_runtime_home() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(folder / "postprocessor.log", maxBytes=1_000_000, backupCount=2,
                                                       encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("lens_next")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    return folder / "postprocessor.log"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="TATUAI_LENS_PostProcessor", description=APP_TITLE)
    parser.add_argument("--selftest", action="store_true", help="autoteste sem rede (não usa a chave)")
    parser.add_argument("--selftest-out", type=Path, help="arquivo JSON com o resultado do autoteste")
    parser.add_argument("--no-gui-check", action="store_true", help="autoteste sem abrir a interface")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(f"{APP_TITLE} {APP_VERSION}")
        return 0
    log_file = setup_logging()
    log = logging.getLogger("lens_next.postprocessor")
    if args.selftest:
        from postprocessor.selftest import run_selftest

        report = run_selftest(gui=not args.no_gui_check)
        report["log_file"] = str(log_file) if log_file else None
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if args.selftest_out:
            args.selftest_out.parent.mkdir(parents=True, exist_ok=True)
            args.selftest_out.write_text(payload, encoding="utf-8")
        if sys.stdout is not None:
            print(payload)
        log.info("autoteste: %s", "ok" if report["ok"] else "falhou")
        return 0 if report["ok"] else 1
    log.info("PostProcessor %s iniciado", APP_VERSION)
    from postprocessor.interface import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
