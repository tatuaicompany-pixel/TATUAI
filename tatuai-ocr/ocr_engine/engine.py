from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import List, Optional

import numpy as np

from ocr_engine.core.cache import SimpleCache
from ocr_engine.core.config import ENGINE_VERSION, EngineConfig
from ocr_engine.core.exceptions import OCREngineError, RecognitionError
from ocr_engine.core.logging_setup import configure_logging, get_logger
from ocr_engine.core.models import DiagnosticsReport, TokenInfo, VariantResult
from ocr_engine.language.detector import detect_language
from ocr_engine.lens.runtime import language_to_tatuai
from ocr_engine.metrics.string_metrics import StringMetrics
from ocr_engine.parsing.parser import ResultParser
from ocr_engine.parsing.validators import collect_warnings
from ocr_engine.postprocessing.consensus import ConsensusEngine
from ocr_engine.postprocessing.normalization import TextNormalizer
from ocr_engine.preprocessing.analyzer import ImageQualityAnalyzer
from ocr_engine.preprocessing.pipeline import Preprocessor
from ocr_engine.quality.calibration import ConfidenceCalibration
from ocr_engine.quality.scorer import QualityScorer
from ocr_engine.recognition.easyocr_engine import TextRecognizer
from ocr_engine.recognition.ensemble import EnsembleSelector
from ocr_engine.recognition.lens_backend import LENS_VARIANT, LensNextBackend
from ocr_engine.recognition.registry import LEGACY_MOTOR, PRODUCTION_MOTOR, build_backend
from ocr_engine.recognition.routing import prefer_tesseract_for_reading_order, should_try_tesseract

logger = get_logger("engine")


class OCREngine:
    def __init__(self, config: Optional[EngineConfig] = None):
        self.config = config or EngineConfig()
        self.config.validate()
        if self.config.cancel_event is None:
            self.config.cancel_event = threading.Event()
        configure_logging(self.config.log_level)
        self.preprocessor = Preprocessor(self.config)
        self.recognizer = TextRecognizer(self.config)
        self.lens = LensNextBackend(self.config)
        self.consensus = ConsensusEngine(self.config)
        self.scorer = QualityScorer(self.config)
        self.calibrator = ConfidenceCalibration()
        self.normalizer = TextNormalizer(self.config)
        self.parser = ResultParser(self.normalizer)
        self.ensemble = EnsembleSelector(self.config)
        self.cache = SimpleCache(max_entries=self.config.cache_max_entries) if self.config.enable_cache else None

    # motores ------------------------------------------------------------------------------------
    def uses_lens(self) -> bool:
        return (self.config.ocr_engine or "").lower() in ("lens_next", "lens")

    def primary_motor(self) -> str:
        if self.uses_lens() and self.lens.available()[0]:
            return PRODUCTION_MOTOR
        return LEGACY_MOTOR

    def warmup(self) -> str:
        """Carrega o motor principal agora (e não na primeira leitura). Devolve o motor carregado."""

        if self.primary_motor() == PRODUCTION_MOTOR:
            try:
                self.lens._runtime().warmup()
                return PRODUCTION_MOTOR
            except Exception as exc:
                logger.warning("Falha ao aquecer o LENS NEXT (%s); carregando EasyOCR", exc)
        self.recognizer.backend._get_reader()
        return LEGACY_MOTOR

    def text_presence_detector(self):
        """(função frame BGR -> polígonos, nome) para a câmera. Usa o detector PP-OCRv5 do LENS quando
        disponível; senão devolve (None, "easyocr_craft") e a câmera usa o CRAFT do EasyOCR."""

        if self.primary_motor() == PRODUCTION_MOTOR:
            runtime = self.lens._runtime()

            def detect(frame):
                boxes = runtime.detect_text_boxes(frame)
                return boxes if boxes is not None else []

            try:
                if runtime.detect_text_boxes(np.zeros((32, 32, 3), dtype=np.uint8)) is not None:
                    return detect, "lens_ppocrv5_det"
            except Exception as exc:
                logger.warning("Detector PP-OCRv5 indisponível para a câmera: %s", exc)
        return None, "easyocr_craft"

    def _run_lens(self, image: np.ndarray, warnings: list, errors: list, timing: dict):
        """Executa o LENS NEXT na página. Devolve (VariantResult | None, diagnóstico, imagem endireitada)."""

        ok, reason = self.lens.available()
        if not ok:
            warnings.append({"code": "LENS_UNAVAILABLE", "message": f"LENS NEXT indisponível: {reason}"})
            return None, {"status": "unavailable", "detail": reason}, image
        result = self.lens.recognize(image, LENS_VARIANT)
        timing["lens_ms"] = result.latency_ms
        if result.error:
            errors.append(f"LENS NEXT: {result.error}")
            warnings.append({"code": "LENS_ERROR", "message": f"LENS NEXT falhou: {result.error}"})
            return None, {"status": "failed", "detail": result.error}, image
        extras = result.extras
        info = dict(extras.get("lens") or {})
        timing.update(info.get("timings") or {})
        warnings.extend(info.pop("warnings", []) or [])
        info.update({
            "status": "ok",
            "engine_id": extras.get("engine_id"),
            "rotation_applied": extras.get("rotation", 0),
            "blocks": extras.get("blocks", []),
            "lines": extras.get("lines", []),
        })
        upright = extras.get("upright_bgr")
        if upright is None:
            upright = image
        if not result.text:
            warnings.append({"code": "LENS_NO_TEXT", "message": "LENS NEXT não encontrou texto nesta página."})
            info["status"] = "no_text"
            return None, info, upright
        variant = VariantResult(
            text=result.text,
            confidence=result.confidence,
            variant=LENS_VARIANT,
            detections=result.detections,
            timing=result.latency_ms,
            motor=PRODUCTION_MOTOR,
        )
        variant.tokens = self._tokenize(result.text, result.detections, LENS_VARIANT)
        return variant, info, upright

    def _run_legacy_variants(self, image, image_quality, all_results, warnings, errors, optimization_events,
                             start_total) -> None:
        """Pipeline legado: variantes de pré-processamento + EasyOCR, com early stop e orçamento de latência."""

        cancel_event = self.config.cancel_event
        variants = self.preprocessor.get_adaptive_variants(image_quality)
        logger.info("Pipeline EasyOCR escolhido: %s", variants)
        deadline = start_total + (self.config.latency_budget_ms / 1000.0)
        global_deadline = start_total + self.config.processing_timeout
        legacy_results: List[VariantResult] = []
        for idx, variant in enumerate(variants):
            if cancel_event is not None and cancel_event.is_set():
                warnings.append({"code": "CANCELLED", "message": "Processamento cancelado pelo usuário."})
                logger.warning("Cancelado após %s variantes", idx)
                break
            now = time.time()
            if now > global_deadline:
                warnings.append({"code": "GLOBAL_TIMEOUT", "message": "Timeout global atingido."})
                break
            if idx > 0 and now > deadline and legacy_results:
                warnings.append(
                    {"code": "LATENCY_BUDGET_EXCEEDED", "message": "Orçamento de latência excedido, parando variantes."}
                )
                break

            t_var = time.time()
            try:
                processed = self.preprocessor.process(image, variant)
                text, confidence, detections, timed_out = self.recognizer.recognize(processed, variant)
                if timed_out:
                    logger.warning("Inferência da variante %s durou mais que processing_timeout", variant)
                var_result = VariantResult(
                    text=text.strip(),
                    confidence=confidence,
                    variant=variant,
                    detections=detections,
                    timing=(time.time() - t_var) * 1000,
                    motor=LEGACY_MOTOR,
                )
                var_result.tokens = self._tokenize(text, detections, variant)
                legacy_results.append(var_result)
                logger.debug(
                    "Variante %s conf=%.1f chars=%s time=%.0fms",
                    variant,
                    confidence,
                    len(text),
                    var_result.timing,
                )
            except OCREngineError as exc:
                logger.error("Erro na variante %s: %s", variant, exc)
                errors.append(f"Variante {variant}: {exc}")
                legacy_results.append(VariantResult("", 0.0, variant, error=str(exc), motor=LEGACY_MOTOR))

            if idx >= 1 and self.config.enable_early_stopping and self._should_early_stop(legacy_results):
                optimization_events.append(
                    {"event": "EARLY_STOP", "after_variants": idx + 1, "reason": "Evidência suficiente alcançada"}
                )
                logger.info("Early stop após %s variantes", idx + 1)
                break
        all_results.extend(legacy_results)

    def process(self, image_path: Path) -> DiagnosticsReport:
        image_path = Path(image_path)
        logger.info("Início OCR path=%s strategy=%s", image_path.name, self.config.strategy_mode)
        start_total = time.time()
        timing = {}
        cancel_event = self.config.cancel_event
        cache_hit = False
        cache_miss = False
        cache_key = None

        if self.cache is not None and image_path.exists():
            image_bytes = image_path.read_bytes()
            cache_key = self.cache.make_key(image_path, self.config, image_bytes)
            cached = self.cache.get(cache_key)
            if cached is not None:
                lookup_ms = (time.time() - start_total) * 1000
                cached.cache_hit = True
                cached.cache_miss = False
                cached.timing_breakdown = {
                    **(cached.timing_breakdown or {}),
                    "original_total_ms": cached.actual_latency_ms,
                    "cache_lookup_ms": lookup_ms,
                }
                cached.actual_latency_ms = lookup_ms
                cached.latency_ms = lookup_ms
                cached.latency_status = "CACHE"
                cached.latency_exceeded = False
                cached.cache_status = "HIT"
                logger.info("Cache hit path=%s lookup=%.1fms", image_path.name, lookup_ms)
                return cached
            cache_miss = True

        t0 = time.time()
        image, meta = self.preprocessor.load_and_resize(image_path)
        timing["load_ms"] = (time.time() - t0) * 1000

        t0 = time.time()
        image_quality = ImageQualityAnalyzer.analyze(image)
        timing["quality_analysis_ms"] = (time.time() - t0) * 1000

        warnings = []
        errors = []
        optimization_events = []
        all_results: List[VariantResult] = []
        use_lens = self.uses_lens()
        lens_result: Optional[VariantResult] = None
        lens_info: dict = {}

        t0_ocr = time.time()
        # 1. Motores LENS NEXT: preparo da página + PP-OCRv5 multiescrita (ou RapidOCR) + layout + escrita/idioma.
        if use_lens and not (cancel_event is not None and cancel_event.is_set()):
            lens_result, lens_info, upright = self._run_lens(image, warnings, errors, timing)
            if lens_info.get("rotation_applied"):
                # A página endireitada passa a ser a página do resultado (e da reserva EasyOCR, se rodar).
                image = upright
                h, w = image.shape[:2]
                meta["processed_dimensions"] = f"{w}x{h}"
                image_quality = ImageQualityAnalyzer.analyze(image)
                optimization_events.append({
                    "event": "LENS_PAGE_ROTATED",
                    "degrees": lens_info["rotation_applied"],
                    "reason": "classificador de orientação de página PP-LCNet_x1_0_doc_ori",
                })
            if lens_result is not None:
                all_results.append(lens_result)

        # 2. Pipeline EasyOCR: modo legado, reserva do LENS, ou comparação no full_analysis.
        lens_ok = lens_result is not None
        run_legacy = (
            not use_lens
            or (not lens_ok and self.config.lens_fallback_to_easyocr)
            or (
                lens_ok
                and self.config.strategy_mode == "full_analysis"
                and self.config.lens_compare_legacy_in_full_analysis
            )
        )
        if run_legacy:
            if use_lens and not lens_ok:
                warnings.append({
                    "code": "LENS_FALLBACK_EASYOCR",
                    "message": "LENS NEXT sem resultado; leitura feita pelo pipeline EasyOCR (reserva).",
                })
                optimization_events.append({"event": "LENS_FALLBACK", "to": LEGACY_MOTOR})
            self._run_legacy_variants(image, image_quality, all_results, warnings, errors, optimization_events,
                                      start_total)

        if not lens_ok and should_try_tesseract(image_quality, self.config):
            tess = build_backend("tesseract", self.config)
            ok, reason = tess.available()
            if ok:
                t_tess = time.time()
                tess_out = tess.recognize(image, "tesseract_raw")
                timing["tesseract_ms"] = (time.time() - t_tess) * 1000
                if tess_out.text and not tess_out.error:
                    all_results.append(
                        VariantResult(
                            text=tess_out.text.strip(),
                            confidence=tess_out.confidence,
                            variant="tesseract_raw",
                            detections=tess_out.detections,
                            timing=tess_out.latency_ms,
                            motor="tesseract",
                        )
                    )
                    logger.info("Tesseract esparso chars=%s conf=%.1f", len(tess_out.text), tess_out.confidence)
                elif tess_out.error:
                    warnings.append({"code": "TESSERACT_ERROR", "message": tess_out.error})
            else:
                warnings.append({"code": "TESSERACT_UNAVAILABLE", "message": reason})

        timing["ocr_ms"] = (time.time() - t0_ocr) * 1000

        t0 = time.time()
        if lens_ok:
            # O LENS é o motor principal: o consenso de variantes EasyOCR só é registrado para comparação.
            best = lens_result
            consensus_report = {
                "selected_variant": LENS_VARIANT,
                "reason": "lens_next_primary",
                "engine_id": lens_info.get("engine_id"),
            }
            legacy = [r for r in all_results if r is not lens_result and r.text and not r.error]
            if legacy:
                legacy_best, legacy_report = self.consensus.select_best(legacy)
                consensus_report["legacy_comparison"] = {
                    "best_variant": legacy_best.variant,
                    "similarity_to_lens": round(StringMetrics.similarity(lens_result.text, legacy_best.text), 4),
                    "legacy_confidence": round(legacy_best.confidence, 2),
                    "legacy_reason": legacy_report.get("reason"),
                }
        elif all_results:
            best, consensus_report = self.consensus.select_best(all_results)
        else:
            best = VariantResult("", 0.0, "none")
            consensus_report = {"selected_variant": "none", "reason": "no_results"}
        tess_hits = [r for r in all_results if r.motor == "tesseract" and r.text]
        if not lens_ok and tess_hits and prefer_tesseract_for_reading_order(best.text, tess_hits[0].text):
            best = tess_hits[0]
            consensus_report = {
                **consensus_report,
                "tesseract_order_override": True,
                "reason": "sparse_document_reading_order",
                "selected_variant": best.variant,
            }
        timing["consensus_ms"] = (time.time() - t0) * 1000

        t0 = time.time()
        calibration = (
            self.calibrator.calibrate(best.confidence)
            if best.text
            else {
                "raw_confidence": 0.0,
                "normalized_confidence": 0.0,
                "calibrated_confidence": 0.0,
                "calibration_status": "heuristic",
            }
        )
        timing["calibration_ms"] = (time.time() - t0) * 1000

        t0 = time.time()
        quality_components = self.scorer.evaluate(best, all_results) if best.text else {"final_score": 0.0}
        quality_score = quality_components.get("final_score", 0.0)
        timing["scoring_ms"] = (time.time() - t0) * 1000

        motors_used = list(dict.fromkeys(r.motor for r in all_results if r.motor)) or [
            PRODUCTION_MOTOR if use_lens else LEGACY_MOTOR
        ]
        if self.config.enable_secondary_backend and quality_score < self.config.secondary_quality_threshold:
            secondary = build_backend(self.config.secondary_backend, self.config)
            ok, reason = secondary.available()
            if ok:
                t_sec = time.time()
                sec_result = secondary.recognize(image, "secondary")
                timing["secondary_ocr_ms"] = (time.time() - t_sec) * 1000
                motors_used.append(secondary.name)
                if sec_result.error:
                    warnings.append({"code": "SECONDARY_ERROR", "message": sec_result.error})
                else:
                    best, ensemble_info = self.ensemble.pick(best, sec_result, quality_score)
                    consensus_report = {**consensus_report, "ensemble": ensemble_info}
                    if ensemble_info.get("decision") == "use_secondary":
                        quality_components = self.scorer.evaluate(best, all_results)
                        quality_score = quality_components.get("final_score", 0.0)
            else:
                warnings.append({"code": "SECONDARY_UNAVAILABLE", "message": reason})

        t0 = time.time()
        tokens = best.tokens or self._tokenize(best.text, best.detections, best.variant)
        parsing = self.parser.parse(best)
        warnings.extend(collect_warnings(best, all_results, image_quality))
        timing["diagnostics_ms"] = (time.time() - t0) * 1000
        # Parser never overwrites OCR text.
        raw_text = best.text
        raw_candidates = {r.variant: r.text for r in all_results if r.text}

        t0 = time.time()
        language = self._language(best.text, lens_info.get("language") if best is lens_result else None)
        timing["language_ms"] = (time.time() - t0) * 1000
        if lens_info and best is not lens_result:
            lens_info = {**lens_info, "selected": False}
        elif lens_info:
            lens_info = {**lens_info, "selected": True}

        total_time = time.time() - start_total
        timing["total_ms"] = total_time * 1000
        latency_ms = total_time * 1000
        latency_exceeded = latency_ms > self.config.latency_budget_ms
        latency_status = "OPTIMAL"
        if latency_exceeded:
            latency_status = "WARNING" if latency_ms < self.config.latency_budget_ms * 1.5 else "EXCEEDED"

        consensus_score = float(quality_components.get("consensus", consensus_report.get("evidence", {}).get("consensus", 0.0)) or 0.0)
        parsing_confidence = float(parsing.get("parsing_confidence", 0.0))
        image_quality_score = float(image_quality.get("image_quality_score", 0.0))
        final_quality = round(
            0.35 * quality_score + 0.25 * (best.confidence) + 0.20 * consensus_score + 0.10 * parsing_confidence + 0.10 * image_quality_score,
            2,
        )

        report = DiagnosticsReport(
            image_name=image_path.name,
            image_path=str(image_path),
            original_dimensions=meta["original_dimensions"],
            processed_dimensions=meta["processed_dimensions"],
            scale_factor=meta["scale_factor"],
            engine_used=self.config.ocr_engine,
            ocr_version=ENGINE_VERSION,
            motors_used=list(dict.fromkeys(motors_used)),
            variants_used=[r.variant for r in all_results],
            selected_variant=best.variant if best.variant else "unknown",
            preprocessing_variant=best.variant if best.variant else "unknown",
            raw_text=raw_text,
            raw_candidates=raw_candidates,
            confidence_type="heuristic",
            language=language,
            primary_engine=PRODUCTION_MOTOR if use_lens else LEGACY_MOTOR,
            fallback_engine=self._fallback_engine(use_lens, lens_ok, motors_used),
            selected_motor=best.motor or (PRODUCTION_MOTOR if use_lens else LEGACY_MOTOR),
            cache_status="MISS" if cache_miss else ("DISABLED" if self.cache is None else "MISS"),
            agreement=round(consensus_score, 2),
            ocr_consistency=round(float(quality_components.get("stability", 0.0) or 0.0), 2),
            pages_processed=1,
            strategy_mode=self.config.strategy_mode,
            processing_time=total_time,
            timing_breakdown=timing,
            latency_status=latency_status,
            latency_target_ms=self.config.latency_budget_ms,
            actual_latency_ms=latency_ms,
            latency_ms=latency_ms,
            latency_exceeded=latency_exceeded,
            budget_remaining_ms=max(0.0, self.config.latency_budget_ms - latency_ms),
            text=best.text,
            engine_confidence=best.confidence,
            calibrated_confidence=calibration.get("calibrated_confidence", 0.0),
            confidence_calibration=calibration,
            quality_score=quality_score,
            quality_components=quality_components,
            image_quality_score=image_quality_score,
            consensus_score=consensus_score,
            parsing_confidence=parsing_confidence,
            final_quality_score=final_quality,
            character_count=len(best.text),
            word_count=len(best.text.split()) if best.text else 0,
            tokens=tokens,
            detections=best.detections,
            all_variants_results=[r.to_dict() for r in all_results],
            consensus_report=consensus_report,
            image_quality=image_quality,
            parsing=parsing,
            warnings=warnings,
            errors=errors,
            optimization_events=optimization_events,
            cache_hit=cache_hit,
            cache_miss=cache_miss,
            cache_entries=len(self.cache.cache) if self.cache else 0,
            device_mode="gpu" if self.config.easyocr_gpu else "cpu",
            gpu_requested=self.config.easyocr_gpu,
            gpu_available=False,
            lens=lens_info,
        )
        logger.info(
            "Fim OCR path=%s variant=%s quality=%.1f latency=%.0fms errors=%s",
            image_path.name,
            report.preprocessing_variant,
            quality_score,
            latency_ms,
            len(errors),
        )
        if self.cache is not None and cache_key and not cache_hit:
            self.cache.put(cache_key, report)
        return report

    @staticmethod
    def _fallback_engine(use_lens: bool, lens_ok: bool, motors_used: List[str]) -> str:
        if use_lens and not lens_ok and LEGACY_MOTOR in motors_used:
            return LEGACY_MOTOR
        if "tesseract" in motors_used:
            return "tesseract"
        return LEGACY_MOTOR if use_lens else ""

    def _language(self, text: str, lens_language: Optional[dict]) -> dict:
        """Idioma pelo LENS (pt/en/es/fr/de/it, por palavras-função); o detector legado (pt/en/es) cobre os casos
        em que o LENS não decide. Nunca levanta exceção."""

        legacy = detect_language(text)
        if lens_language is None and self.uses_lens() and text:
            try:
                identified = self.lens._runtime().identify_text(text, self.config.lens_language_candidates)
                lens_language = (identified or {}).get("language")
            except Exception as exc:  # pragma: no cover - idioma nunca derruba o OCR
                logger.warning("Idioma pelo LENS falhou: %s", exc)
        converted = language_to_tatuai(lens_language)
        if converted is None:
            return legacy
        if converted.get("code") == "unknown" and legacy.get("code") != "unknown":
            return {**legacy, "lens": converted}
        return {**converted, "legacy": {k: legacy.get(k) for k in ("code", "confidence", "status", "method")}}

    def _should_early_stop(self, results: List[VariantResult]) -> bool:
        valid = [r for r in results if r.text and not r.error]
        if len(valid) < 2:
            return False
        best, _ = self.consensus.select_best(valid)
        quality = self.scorer.evaluate(best, valid)
        th = self.config.early_stop_threshold * 100
        return (
            best.confidence >= th
            and quality.get("consensus", 0.0) >= th
            and quality.get("stability", 0.0) >= th
            and quality.get("final_score", 0.0) >= th
        )

    def _tokenize(self, text, detections, variant=""):
        if not text:
            return []
        tokens = []
        for word in text.split():
            bbox = None
            conf = 0.0
            for det in detections:
                if det.text.strip() == word:
                    bbox = det.bbox
                    conf = det.confidence
                    break
            tokens.append(
                TokenInfo(
                    text=word,
                    length=len(word),
                    is_alpha=word.isalpha(),
                    is_numeric=word.isdigit(),
                    variant=variant,
                    confidence=conf,
                    bbox=bbox,
                )
            )
        return tokens


    def process_document(self, image_paths: List[Path], source_name: str = "", pages_total: int | None = None, truncated: bool = False) -> DiagnosticsReport:
        paths = [Path(p) for p in image_paths]
        if not paths:
            raise OCREngineError("Nenhuma página para processar.")
        if len(paths) == 1:
            report = self.process(paths[0])
            report.page_count = 1
            report.pages_total = pages_total or 1
            report.pages_processed = 1
            report.pdf_truncated = truncated
            report.pages = [{
                "index": 1,
                "text": report.text,
                "latency_ms": report.actual_latency_ms,
                "quality_score": report.quality_score,
                "motor": report.selected_motor,
            }]
            if source_name:
                report.request_file_name = source_name
            return report

        page_reports = []
        for path in paths:
            page_reports.append(self.process(path))
        texts = []
        pages = []
        warnings = []
        errors = []
        latency = 0.0
        for i, page in enumerate(page_reports, 1):
            texts.append(f"— Página {i} —\n{page.text}".strip())
            pages.append({
                "index": i,
                "text": page.text,
                "latency_ms": page.actual_latency_ms,
                "quality_score": page.quality_score,
                "engine_confidence": page.engine_confidence,
                "variant": page.preprocessing_variant,
                "motor": page.selected_motor,
            })
            warnings.extend(page.warnings)
            errors.extend(page.errors)
            latency += page.actual_latency_ms
        merged = "\n\n".join(texts).strip()
        best_conf = max((p.engine_confidence for p in page_reports), default=0.0)
        quality = sum(p.quality_score for p in page_reports) / len(page_reports)
        use_lens = self.uses_lens()
        lens_pages = [{"index": i, **p.lens} for i, p in enumerate(page_reports, 1) if p.lens]
        lens_summary: dict = {}
        if lens_pages:
            plain = "\n\n".join(p.text for p in page_reports if p.text)
            identified = None
            try:
                identified = self.lens._runtime().identify_text(plain, self.config.lens_language_candidates)
            except Exception as exc:  # pragma: no cover
                logger.warning("Idioma do documento pelo LENS falhou: %s", exc)
            lens_summary = {
                "status": "ok" if any(p.get("status") == "ok" for p in lens_pages) else lens_pages[0].get("status"),
                "pages": lens_pages,
                **(identified or {}),
            }
        language = self._language(
            "\n\n".join(p.text for p in page_reports if p.text),
            (lens_summary.get("language") if lens_summary else None),
        )
        report = DiagnosticsReport(
            image_name=source_name or paths[0].name,
            image_path=str(paths[0]),
            request_file_name=source_name,
            engine_used=self.config.ocr_engine,
            ocr_version=ENGINE_VERSION,
            motors_used=list(dict.fromkeys(sum((p.motors_used for p in page_reports), [])))
            or [PRODUCTION_MOTOR if use_lens else LEGACY_MOTOR],
            variants_used=["multipage"],
            selected_variant="multipage",
            preprocessing_variant="multipage",
            raw_text=merged,
            confidence_type="heuristic",
            language=language,
            primary_engine=PRODUCTION_MOTOR if use_lens else LEGACY_MOTOR,
            fallback_engine=next((p.fallback_engine for p in page_reports if p.fallback_engine), ""),
            lens=lens_summary,
            selected_motor=(
                page_reports[0].selected_motor
                if len({p.selected_motor for p in page_reports}) == 1
                else "misto"
            ),
            cache_status="MIXED" if any(p.cache_hit for p in page_reports) else "MISS",
            pages_processed=len(page_reports),
            strategy_mode=self.config.strategy_mode,
            processing_time=latency / 1000.0,
            actual_latency_ms=latency,
            latency_ms=latency,
            latency_target_ms=self.config.latency_budget_ms,
            latency_exceeded=latency > self.config.latency_budget_ms,
            latency_status="EXCEEDED" if latency > self.config.latency_budget_ms else "OPTIMAL",
            text=merged,
            engine_confidence=best_conf,
            quality_score=round(quality, 2),
            final_quality_score=round(quality, 2),
            character_count=len(merged),
            word_count=len(merged.split()) if merged else 0,
            warnings=warnings,
            errors=errors,
            page_count=len(page_reports),
            pages_total=pages_total or len(page_reports),
            pages=pages,
            pdf_truncated=truncated,
            pdf_first_page_only=False,
        )
        report.parsing = self.parser.parse(VariantResult(merged, best_conf, "multipage"))
        report.parsing_confidence = float(report.parsing.get("parsing_confidence", 0.0))
        return report


def process_image(image_path: str, config: Optional[EngineConfig] = None) -> DiagnosticsReport:
    return OCREngine(config).process(Path(image_path))
