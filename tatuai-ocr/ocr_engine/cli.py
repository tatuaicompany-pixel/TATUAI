from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.logging_setup import configure_logging, get_logger
from ocr_engine.engine import process_image

logger = get_logger("cli")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="TATUAI OCR Engine")
    parser.add_argument("--image", type=str, help="Processar uma imagem")
    parser.add_argument("--self-test", action="store_true", help="Executar testes internos de métricas")
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--accurate", action="store_true")
    parser.add_argument("--balanced", action="store_true")
    parser.add_argument("--max-latency", type=float, default=1700.0)
    parser.add_argument("--all-variants", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--log-level", default="INFO")
    return parser


def config_from_args(args) -> EngineConfig:
    config = EngineConfig()
    if args.fast:
        config.strategy_mode = "fast"
    if args.accurate:
        config.strategy_mode = "accuracy"
    if args.balanced:
        config.strategy_mode = "balanced"
    if args.all_variants:
        config.enable_all_variants = True
    config.latency_budget_ms = args.max_latency
    config.enable_cache = not args.no_cache
    config.easyocr_gpu = args.gpu
    config.log_level = args.log_level
    return config


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)

    if args.self_test:
        from tests.test_metrics import run_self_test

        return 0 if run_self_test() else 1
    if args.image:
        result = process_image(args.image, config_from_args(args))
        if args.json:
            print(result.to_json())
        else:
            print(result.summary())
            print("\nTEXTO RECONHECIDO:")
            print(result.text or "(nenhum texto)")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
