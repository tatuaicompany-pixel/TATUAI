from __future__ import annotations

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import OCRDetection, VariantResult
from ocr_engine.parsing.parser import ResultParser
from ocr_engine.postprocessing.consensus import ConsensusEngine
from ocr_engine.postprocessing.normalization import TextNormalizer
from ocr_engine.postprocessing.reconstruction import TextReconstructor
from ocr_engine.quality.scorer import QualityScorer


def test_consensus_does_not_pick_highest_confidence_alone():
    config = EngineConfig()
    engine = ConsensusEngine(config)
    noisy = VariantResult("xxxx xxxx xxxx", 99.0, "adaptive_threshold")
    good = VariantResult("Capítulo I: O início", 71.0, "grayscale_denoise_contrast")
    similar = VariantResult("Capítulo I: O inicio", 70.0, "raw")
    best, report = engine.select_best([noisy, good, similar])
    assert best.variant != "adaptive_threshold"
    assert report["reason"] == "highest_evidence_weighted_score"


def test_token_consensus_uses_alignment():
    config = EngineConfig()
    engine = ConsensusEngine(config)
    a = VariantResult("o gato preto", 80.0, "a")
    b = VariantResult("gato preto", 80.0, "b")
    summary = engine.token_consensus(a, [a, b])
    tokens = [item["token"] for item in summary]
    assert tokens == ["o", "gato", "preto"]


def test_quality_empty_text_is_zero():
    scorer = QualityScorer(EngineConfig())
    scores = scorer.evaluate(VariantResult("", 0.0, "none"), [])
    assert scores["final_score"] == 0.0


def test_reconstruction_sorts_by_position():
    dets = [
        OCRDetection("mundo", 0.9, [[80, 10], [120, 10], [120, 30], [80, 30]]),
        OCRDetection("Olá", 0.9, [[10, 10], [40, 10], [40, 30], [10, 30]]),
    ]
    assert TextReconstructor.reconstruct_from_detections(dets) == "Olá mundo"


def test_parser_extracts_email_and_date():
    parser = ResultParser(TextNormalizer())
    result = VariantResult("Contato: ana@tatu.ai em 02/09/2026", 80.0, "raw")
    parsed = parser.parse(result)
    assert parsed["emails"] == ["ana@tatu.ai"]
    assert parsed["dates"] == ["02/09/2026"]
    assert parsed["parsing_confidence"] > 0
