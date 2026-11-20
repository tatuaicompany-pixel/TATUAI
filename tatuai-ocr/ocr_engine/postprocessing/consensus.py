from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import VariantResult
from ocr_engine.metrics.string_metrics import EditAlign, StringMetrics
from ocr_engine.quality.features import TextFeatures


class ConsensusEngine:
    """Seleciona o resultado por evidência ponderada, não só pela confidence."""

    def __init__(self, config: EngineConfig):
        self.config = config

    def select_best(self, results: List[VariantResult]) -> Tuple[VariantResult, Dict[str, Any]]:
        if not results:
            return VariantResult("", 0.0, "none"), {"selected_variant": "none", "reason": "no_results"}
        valid = [r for r in results if r.text and not r.error]
        if not valid:
            best = results[0]
            return best, {"selected_variant": best.variant, "reason": "fallback_first"}
        if len(valid) == 1:
            return valid[0], {"selected_variant": valid[0].variant, "reason": "only_one_result"}

        scored = []
        for result in valid:
            evidence = self._evidence_score(result, valid)
            scored.append((evidence["final_score"], result, evidence))
        scored.sort(key=lambda item: item[0], reverse=True)
        best = scored[0][1]
        return best, {
            "selected_variant": best.variant,
            "reason": "highest_evidence_weighted_score",
            "evidence": scored[0][2],
            "token_consensus": self.token_consensus(best, valid),
            "all_evidence": [
                {"variant": result.variant, "final_score": evidence["final_score"], "evidence": evidence}
                for _, result, evidence in scored
            ],
        }

    def _evidence_score(self, result: VariantResult, all_results: List[VariantResult]) -> Dict[str, Any]:
        others = [r for r in all_results if r is not result]
        mean_cer = 0.0
        levenshtein_agreement = 100.0
        if others:
            sims = [StringMetrics.similarity(result.text, r.text) for r in others]
            consensus = float(sum(sims) / len(sims) * 100.0)
            stability = sum(1 for s in sims if s >= self.config.similarity_threshold) / len(sims) * 100.0
            peer_cers = [float(StringMetrics.evaluate_pair(result.text, other.text)["cer"]) for other in others]
            mean_cer = float(sum(peer_cers) / len(peer_cers)) if peer_cers else 0.0
            levenshtein_agreement = max(0.0, (1.0 - mean_cer) * 100.0)
        else:
            consensus = 100.0
            stability = 100.0
        max_len = max((len(r.text) for r in all_results), default=1)
        completeness = (len(result.text) / max_len * 100.0) if max_len else 0.0
        weights = self.config.quality_weights
        total = sum(weights.values()) or 1.0
        w = {k: v / total for k, v in weights.items()}
        components = {
            "engine_confidence": result.confidence,
            "consensus": consensus,
            "stability": stability,
            "structural": TextFeatures.structural(result.text),
            "completeness": completeness,
            "plausibility": TextFeatures.plausibility(result.text),
            "diacritic_preservation": TextFeatures.pairwise_f1(result, all_results, "diacritic"),
            "punctuation_preservation": TextFeatures.pairwise_f1(result, all_results, "punctuation"),
            "spatial_consistency": TextFeatures.spatial(result),
            "line_structure": TextFeatures.line_structure(result.text),
            "levenshtein_agreement": levenshtein_agreement,
        }
        final = sum(components.get(k, 0.0) * w.get(k, 0.0) for k in w)
        final = max(0.0, final - min(15.0, mean_cer * 20.0))
        rounded = {k: round(v, 2) for k, v in components.items()}
        rounded["final_score"] = round(final, 2)
        rounded["mean_cer_to_peers"] = round(mean_cer, 4)
        return rounded

    def token_consensus(self, best: VariantResult, all_results: List[VariantResult]) -> List[Dict[str, Any]]:
        """Alinha tokens por edição, não por índice bruto."""
        result = []
        best_tokens = best.text.split()
        for other in all_results:
            if other is best:
                continue
            ops = EditAlign.token_alignment(best_tokens, other.text.split())
            for op, ref, hyp in ops:
                if op == "D":
                    continue
                if op == "I":
                    continue
                similarity = 1.0 if op == "M" else StringMetrics.similarity(ref or "", hyp or "")
                result.append(
                    {
                        "token": ref,
                        "other_variant": other.variant,
                        "other_text": hyp,
                        "operation": op,
                        "similarity": round(similarity, 3),
                    }
                )
        support: Dict[str, List[float]] = {}
        for item in result:
            support.setdefault(item["token"], []).append(item["similarity"])
        summary = []
        for token in best_tokens:
            sims = support.get(token, [])
            above = sum(1 for s in sims if s >= self.config.similarity_threshold)
            summary.append(
                {
                    "token": token,
                    "aligned_comparisons": len(sims),
                    "support": above,
                    "stability": round((above / len(all_results) * 100.0) if all_results else 0.0, 2),
                    "decision": token,
                }
            )
        return summary
