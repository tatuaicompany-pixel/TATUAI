# Benchmark da revisão pós-OCR — 2026-11-12

- Corpus: `llm-postprocess/pt-1` (26 itens; erros de OCR sintéticos; ver `lab/llm_postprocess/corpus_pt.py`)
- Benchmark: `llm-postprocess-bench/1` · métricas `lab/metrics.py` (normalização `fiel` = NFC)
- Modelo Groq: não executado

| Provedor | Modo | CER antes | CER depois | Δ CER (p.p.) | WER antes | WER depois | Δ WER (p.p.) | Precisão | Revocação | F1 | Alterações indevidas em palavras corretas | Itens limpos alterados | Requisições | Tokens | Latência média |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| none | - | 3.55% | 3.55% | 0.0 | 17.72% | 17.72% | 0.0 | — | 0.00% | 0.00% | 0 | 0/6 | 0 | 0 | — ms |
| sim-adversarial | selective | 3.55% | 0.37% | -3.186 | 17.72% | 2.11% | -15.612 | 100.00% | 88.10% | 93.67% | 0 | 0/6 | 17 | 0 | — ms |
| sim-adversarial | contextual | 3.55% | 0.18% | -3.37 | 17.72% | 1.27% | -16.456 | 100.00% | 92.86% | 96.30% | 0 | 0/6 | 26 | 0 | 0.6 ms |

Observações:
- `sim-adversarial` é SIMULAÇÃO: mede o validador diante de um LLM que acerta tudo e também tenta alterações indevidas. Não é medida da Groq.
- Precisão/revocação contam palavras por posição (o corpus preserva o número de palavras).
- CER/WER: menor é melhor; Δ negativo = melhora em relação ao OCR.
