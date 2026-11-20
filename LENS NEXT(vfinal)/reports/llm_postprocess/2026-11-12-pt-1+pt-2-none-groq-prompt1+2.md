# Benchmark da revisão pós-OCR — 2026-11-12

- Corpora: `llm-postprocess/pt-1` (26 itens), `llm-postprocess/pt-2` (22 itens) — erros de OCR sintéticos; ver `lab/llm_postprocess/corpus_pt*.py`
- Benchmark: `llm-postprocess-bench/2` · métricas `lab/metrics.py` (normalização `fiel` = NFC)
- Modelo Groq: openai/gpt-oss-120b

| Corpus | Provedor | Prompt | Modo | CER antes | CER depois | WER antes | WER depois | Precisão | Revocação | F1 | Alterações indevidas (total / em palavras corretas) | Itens limpos alterados | Requisições | Tokens (entrada/saída) | Latência média | Situações |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| llm-postprocess/pt-1 | none | - | - | 3.55% | 3.55% | 17.72% | 17.72% | — | 0.00% | 0.00% | 0 / 0 | 0/6 | 0 | 0 (0/0) | — ms | {"baseline": 26} |
| llm-postprocess/pt-1 | groq | ocr-review-prompt/1 | selective | 3.55% | 0.98% | 17.72% | 5.06% | 100.00% | 71.43% | 83.33% | 0 / 0 | 0/6 | 19 | 17217 (13513/3704) | 1902.2 ms | {"applied": 19, "not_needed": 7} |
| llm-postprocess/pt-1 | groq | ocr-review-prompt/1 | contextual | 3.55% | 0.86% | 17.72% | 4.22% | 100.00% | 76.19% | 86.49% | 0 / 0 | 0/6 | 26 | 22828 (18222/4606) | 2896.0 ms | {"applied": 20, "no_changes": 6} |
| llm-postprocess/pt-1 | groq | ocr-review-prompt/2 | selective | 3.55% | 0.80% | 17.72% | 3.80% | 100.00% | 78.57% | 88.00% | 0 / 0 | 0/6 | 19 | 22342 (17560/4782) | 7235.2 ms | {"applied": 19, "not_needed": 7} |
| llm-postprocess/pt-1 | groq | ocr-review-prompt/2 | contextual | 3.55% | 0.74% | 17.72% | 3.80% | 100.00% | 78.57% | 88.00% | 0 / 0 | 0/6 | 26 | 29141 (23760/5381) | 4644.2 ms | {"applied": 19, "all_rejected": 1, "no_changes": 6} |
| llm-postprocess/pt-2 | none | - | - | 3.67% | 3.67% | 20.73% | 20.73% | — | 0.00% | 0.00% | 0 / 0 | 0/6 | 0 | 0 (0/0) | — ms | {"baseline": 22} |
| llm-postprocess/pt-2 | groq | ocr-review-prompt/1 | selective | 3.67% | 2.17% | 20.73% | 12.80% | 100.00% | 38.24% | 55.32% | 0 / 0 | 0/6 | 10 | 8566 (7065/1501) | 2728.1 ms | {"applied": 10, "not_needed": 12} |
| llm-postprocess/pt-2 | groq | ocr-review-prompt/1 | contextual | 3.67% | 1.32% | 20.73% | 7.93% | 100.00% | 61.76% | 76.36% | 0 / 0 | 0/6 | 22 | 18129 (15225/2904) | 2853.0 ms | {"applied": 15, "all_rejected": 1, "no_changes": 6} |
| llm-postprocess/pt-2 | groq | ocr-review-prompt/2 | selective | 3.67% | 1.60% | 20.73% | 9.15% | 100.00% | 55.88% | 71.70% | 0 / 0 | 0/6 | 10 | 11423 (9195/2228) | 4773.5 ms | {"applied": 10, "not_needed": 12} |
| llm-postprocess/pt-2 | groq | ocr-review-prompt/2 | contextual | 3.67% | 0.38% | 20.73% | 2.44% | 100.00% | 88.24% | 93.75% | 0 / 0 | 0/6 | 22 | 24126 (19911/4215) | 3263.5 ms | {"applied": 16, "no_changes": 6} |

Observações:
- `sim-adversarial` é SIMULAÇÃO: mede o validador diante de um LLM que acerta tudo e também tenta alterações indevidas. Não é medida da Groq.
- Precisão/revocação contam palavras por posição (os corpora preservam o número de palavras).
- CER/WER: menor é melhor. Cada execução real é uma amostra: a saída do LLM varia entre execuções.
- Situações `unavailable`/`partial` indicam falha de API (ex.: limite de requisições): o item ficou com o texto do OCR.
