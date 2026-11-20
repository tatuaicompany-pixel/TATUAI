from __future__ import annotations

import string
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple


class EditAlign:
    """Alinhamento de edição com memória reduzida para distância."""

    @staticmethod
    def levenshtein_row(a, b) -> int:
        if a == b:
            return 0
        if len(a) < len(b):
            a, b = b, a
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            curr = [i]
            for j, cb in enumerate(b, 1):
                insert = curr[-1] + 1
                delete = prev[j] + 1
                substitute = prev[j - 1] + (ca != cb)
                curr.append(min(insert, delete, substitute))
            prev = curr
        return prev[-1]

    @staticmethod
    def backtrack_operations(a: str, b: str) -> Tuple[List[Tuple[str, str, str]], int, int, int]:
        m, n = len(a), len(b)
        dp = [[0] * (n + 1) for _ in range(m + 1)]
        for i in range(m + 1):
            dp[i][0] = i
        for j in range(n + 1):
            dp[0][j] = j
        for i in range(1, m + 1):
            for j in range(1, n + 1):
                cost = 0 if a[i - 1] == b[j - 1] else 1
                dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
        ops: List[Tuple[str, str, str]] = []
        i, j = m, n
        ins = dele = subs = 0
        while i > 0 or j > 0:
            if i > 0 and j > 0 and a[i - 1] == b[j - 1]:
                ops.append(("M", a[i - 1], b[j - 1]))
                i -= 1
                j -= 1
            elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
                ops.append(("S", a[i - 1], b[j - 1]))
                subs += 1
                i -= 1
                j -= 1
            elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
                ops.append(("D", a[i - 1], ""))
                dele += 1
                i -= 1
            else:
                ops.append(("I", "", b[j - 1]))
                ins += 1
                j -= 1
        ops.reverse()
        return ops, ins, dele, subs

    @staticmethod
    def character_alignment(a: str, b: str) -> List[Tuple[Optional[str], Optional[str]]]:
        ops, _, _, _ = EditAlign.backtrack_operations(a, b)
        return [(ref or None, hyp or None) for _, ref, hyp in ops]

    @staticmethod
    def token_alignment(ref_tokens: List[str], hyp_tokens: List[str]) -> List[Tuple[str, Optional[str], Optional[str]]]:
        m, n = len(ref_tokens), len(hyp_tokens)
        dp = [[0] * (n + 1) for _ in range(m + 1)]
        for i in range(m + 1):
            dp[i][0] = i
        for j in range(n + 1):
            dp[0][j] = j
        for i in range(1, m + 1):
            for j in range(1, n + 1):
                cost = 0 if ref_tokens[i - 1] == hyp_tokens[j - 1] else 1
                dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
        ops: List[Tuple[str, Optional[str], Optional[str]]] = []
        i, j = m, n
        while i > 0 or j > 0:
            if i > 0 and j > 0 and ref_tokens[i - 1] == hyp_tokens[j - 1]:
                ops.append(("M", ref_tokens[i - 1], hyp_tokens[j - 1]))
                i -= 1
                j -= 1
            elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
                ops.append(("S", ref_tokens[i - 1], hyp_tokens[j - 1]))
                i -= 1
                j -= 1
            elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
                ops.append(("D", ref_tokens[i - 1], None))
                i -= 1
            else:
                ops.append(("I", None, hyp_tokens[j - 1]))
                j -= 1
        ops.reverse()
        return ops

    @staticmethod
    def token_edit_counts(ref_tokens: List[str], hyp_tokens: List[str]) -> Tuple[List, int, int, int, int]:
        ops = EditAlign.token_alignment(ref_tokens, hyp_tokens)
        ins = sum(1 for op, _, _ in ops if op == "I")
        dele = sum(1 for op, _, _ in ops if op == "D")
        subs = sum(1 for op, _, _ in ops if op == "S")
        return ops, ins, dele, subs, ins + dele + subs


class StringMetrics:
    PUNCT = set(string.punctuation) | set("¡¿—–“”‘’")

    @staticmethod
    def similarity(a: str, b: str, method: str = "levenshtein") -> float:
        if not a or not b:
            return 0.0
        if a == b:
            return 1.0
        if method == "difflib":
            import difflib

            return difflib.SequenceMatcher(None, a, b).ratio()
        dist = EditAlign.levenshtein_row(a, b)
        return max(0.0, 1.0 - dist / max(len(a), len(b)))

    @staticmethod
    def calculate_cer(reference: str, hypothesis: str, normalized: bool = True) -> Dict[str, Any]:
        if not reference:
            dist = len(hypothesis) if hypothesis else 0
            return {
                "cer": 1.0 if hypothesis else 0.0,
                "edit_distance": dist,
                "insertions": dist,
                "deletions": 0,
                "substitutions": 0,
                "reference_length": 0,
                "hypothesis_length": len(hypothesis or ""),
                "normalized": normalized,
            }
        dist = EditAlign.levenshtein_row(reference, hypothesis)
        _, ins, dele, subs = EditAlign.backtrack_operations(reference, hypothesis)
        cer = dist / len(reference) if normalized else dist
        return {
            "cer": cer,
            "edit_distance": dist,
            "insertions": ins,
            "deletions": dele,
            "substitutions": subs,
            "reference_length": len(reference),
            "hypothesis_length": len(hypothesis),
            "normalized": normalized,
        }

    @staticmethod
    def calculate_wer(reference: str, hypothesis: str, normalized: bool = True) -> Dict[str, Any]:
        ref_words = reference.split()
        hyp_words = hypothesis.split()
        if not ref_words:
            dist = len(hyp_words) if hyp_words else 0
            return {
                "wer": 1.0 if hyp_words else 0.0,
                "edit_distance": dist,
                "insertions": dist,
                "deletions": 0,
                "substitutions": 0,
                "reference_words": 0,
                "hypothesis_words": len(hyp_words),
                "normalized": normalized,
            }
        _, ins, dele, subs, dist = EditAlign.token_edit_counts(ref_words, hyp_words)
        wer = dist / len(ref_words) if normalized else dist
        return {
            "wer": wer,
            "edit_distance": dist,
            "insertions": ins,
            "deletions": dele,
            "substitutions": subs,
            "reference_words": len(ref_words),
            "hypothesis_words": len(hyp_words),
            "normalized": normalized,
        }

    @staticmethod
    def character_prf(reference: str, hypothesis: str) -> Dict[str, float]:
        pairs = EditAlign.character_alignment(reference, hypothesis)
        tp = sum(1 for r, h in pairs if r == h and r is not None)
        fp = sum(1 for r, h in pairs if r != h and h is not None)
        fn = sum(1 for r, h in pairs if r != h and r is not None)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}

    @staticmethod
    def token_prf(reference: str, hypothesis: str) -> Dict[str, float]:
        ops = EditAlign.token_alignment(reference.split(), hypothesis.split())
        tp = sum(1 for op, _, _ in ops if op == "M")
        fp = sum(1 for op, _, _ in ops if op in ("S", "I"))
        fn = sum(1 for op, _, _ in ops if op in ("S", "D"))
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}

    @staticmethod
    def _extract_diacritic_marks(s: str) -> List[Tuple[str, str]]:
        decomposed = unicodedata.normalize("NFD", s)
        items: List[Tuple[str, str]] = []
        for ch in decomposed:
            if unicodedata.combining(ch):
                if items:
                    base, marks = items[-1]
                    items[-1] = (base, marks + ch)
            else:
                items.append((ch, ""))
        return items

    @staticmethod
    def diacritic_metrics(reference: str, hypothesis: str) -> Dict[str, Any]:
        ref_items = StringMetrics._extract_diacritic_marks(reference)
        hyp_items = StringMetrics._extract_diacritic_marks(hypothesis)
        ref_bases = "".join(base for base, _ in ref_items)
        hyp_bases = "".join(base for base, _ in hyp_items)
        pairs = EditAlign.character_alignment(ref_bases, hyp_bases)
        tp = fp = fn = 0
        idx_ref = idx_hyp = 0
        for r_char, h_char in pairs:
            if r_char is not None and h_char is not None:
                ref_marks = ref_items[idx_ref][1] if idx_ref < len(ref_items) else ""
                hyp_marks = hyp_items[idx_hyp][1] if idx_hyp < len(hyp_items) else ""
                ref_set = Counter(ref_marks)
                hyp_set = Counter(hyp_marks)
                common = ref_set & hyp_set
                tp += sum(common.values())
                fp += sum((hyp_set - ref_set).values())
                fn += sum((ref_set - hyp_set).values())
            idx_ref += 1 if r_char is not None else 0
            idx_hyp += 1 if h_char is not None else 0
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        ref_mark_count = sum(len(marks) for _, marks in ref_items)
        exact = tp == ref_mark_count and fp == 0 and fn == 0
        return {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "exact_match": exact,
            "preservation_rate": recall,
        }

    @staticmethod
    def punctuation_metrics(reference: str, hypothesis: str) -> Dict[str, Any]:
        ref_seq = "".join(c for c in reference if c in StringMetrics.PUNCT)
        hyp_seq = "".join(c for c in hypothesis if c in StringMetrics.PUNCT)
        pairs = EditAlign.character_alignment(ref_seq, hyp_seq)
        tp = sum(1 for r, h in pairs if r == h and r is not None)
        fp = sum(1 for r, h in pairs if r != h and h is not None)
        fn = sum(1 for r, h in pairs if r != h and r is not None)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        return {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "exact_match": tp == len(ref_seq) and fp == 0 and fn == 0,
            "preservation_rate": recall,
        }

    @staticmethod
    def evaluate_pair(reference: str, hypothesis: str) -> Dict[str, Any]:
        cer = StringMetrics.calculate_cer(reference, hypothesis)
        wer = StringMetrics.calculate_wer(reference, hypothesis)
        return {
            "cer": cer["cer"],
            "wer": wer["wer"],
            "character_accuracy": 1.0 - cer["cer"],
            "word_accuracy": 1.0 - wer["wer"],
            "cer_detail": cer,
            "wer_detail": wer,
            "character_prf": StringMetrics.character_prf(reference, hypothesis),
            "token_prf": StringMetrics.token_prf(reference, hypothesis),
            "diacritic": StringMetrics.diacritic_metrics(reference, hypothesis),
            "punctuation": StringMetrics.punctuation_metrics(reference, hypothesis),
        }
