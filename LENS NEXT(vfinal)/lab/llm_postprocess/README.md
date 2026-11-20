# LAB — benchmark da revisão pós-OCR por LLM

Mede se a revisão (Groq + validador local) **realmente** melhora a transcrição: CER e WER do texto final contra a
referência (ground truth), comparados aos do OCR. Nunca usa a confiança do LLM como medida de acurácia.

- `corpus_pt.py` — `llm-postprocess/pt-1`: 26 itens em português (20 com erros sintéticos típicos de OCR, 6 sem
  erro para medir correção indevida) e a lista de alterações indevidas do provedor simulado. Usado no
  desenvolvimento do validador e do prompt.
- `corpus_pt2.py` — `llm-postprocess/pt-2`: 22 itens de VALIDAÇÃO separada, escritos antes de medir o prompt v2,
  com armadilhas de correção excessiva (palavras válidas parecidas com formas acentuadas, termo estrangeiro).
  Decisões entre versões de prompt se baseiam neste corpus.
- `bench_cli.py` — provedores `none` (linha de base), `groq` (API real; exige chave e consome créditos) e
  `sim-adversarial` (SIMULAÇÃO de um LLM que acerta tudo e também tenta alterações indevidas: mede o validador, não a
  Groq). Métricas de `lab/metrics.py` (`lnx-bench-1`). Saída em `reports/llm_postprocess/<data>-<provedores>.{json,md}`.

```powershell
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
& $py -X utf8 lab\llm_postprocess\bench_cli.py --provider none sim-adversarial --mode selective contextual
& $py -X utf8 lab\llm_postprocess\bench_cli.py --provider none groq --mode selective contextual   # com GROQ_API_KEY
& $py -X utf8 lab\llm_postprocess\bench_cli.py --corpus pt-1 pt-2 --provider none groq --prompt 1 2   # comparar prompts
```

Cuidados: o corpus é pequeno e sintético e foi usado durante o desenvolvimento do validador (risco de sobreajuste);
os relatórios `-validador-v1/v2/v3` registram essa evolução. A conclusão sobre a Groq exige a execução real e,
depois, documentos reais com transcrição de referência.
