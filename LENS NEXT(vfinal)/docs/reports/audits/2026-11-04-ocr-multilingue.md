# Auditoria e validação do OCR multiescrita PP-OCRv5 — 2026-11-04

- **Escopo:** missão "LENS_NEXT | Multilingual OCR Engineering" de 2026-11-04: auditar, completar e validar o suporte
  multilíngue com os reconhecedores oficiais PP-OCRv5 mobile.
- **Especificações seguidas:** skills `ppocrv5-mobile-multilingual-engineering`, `ocr-image-degradation-binarization`
  e `skills-engineering-charter-lens-next` (todas disponíveis e lidas na íntegra).
- **Runtime:** `C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe`, Python 3.12.10, `sys.prefix` = o venv,
  `sys.base_prefix` = `pythoncore-3.12-64`. Nenhuma dependência instalada; nenhum outro interpretador usado.
- **Relacionados:** [cobertura medida](../../ai/language-coverage.md) · [registro de modelos](../../ai/model-registry.md) ·
  [ADR-0007](../../architecture/decisions/ADR-0007-ppocrv5-onnx-multiescrita.md) · [API](../../api/endpoints.md)

## 1. Estado inicial encontrado

- Branch `feat/ppocrv5-multiescrita`, último commit `f4b283e` (baseline). 68 caminhos alterados sem commit: a
  integração PP-OCRv5 multiescrita inteira (`recognition/ppocrv5/`: manifesto, roteador por sondagem `probe-ctc/1`,
  bidi, operações ONNX, armazenamento de modelos com SHA256), preparo de página, API `GET /api/v1/ocr/scripts`,
  seletor de escrita na interface, LAB `lab/ppocrv5/`, ADR-0007 e docs. Tudo preservado.
- 12 reconhecedores PP-OCRv5 mobile + detector + 2 classificadores de orientação instalados em
  `%USERPROFILE%\.tatuai\lens-next\models`, revisões fixadas, hashes no manifesto. Execução via onnxruntime (CPU);
  o PaddlePaddle não está no venv da aplicação (decisão do ADR-0007).
- Partição C da triagem sintética já medida (`reports/ppocrv5/triage_C_20261104/`), mas **não analisada**:
  `docs/ai/language-coverage.md` tinha matriz, resultados, paridade e limitações como "pendente", e todos os
  reconhecedores estavam `not_validated` no código.
- Paridade ONNX × Paddle nativo: a execução nativa tinha falhado (sem `native.json`).
- Suíte: 154 passam, 1 falha preexistente (`test_handwriting_detector.py::test_manuscrito_misturado_com_impresso_na_mesma_pagina`).

## 2. O que foi feito

| Arquivo | Mudança |
|---|---|
| `lab/ppocrv5/report_cli.py` (novo) | Relatório por reconhecedor, idioma e total a partir de um `results.json`: CER com IC 95%, CER por grafema, WER (não reportado para escritas sem espaço), EM por página e linha, acerto da escrita, proxy de detecção, falhas, p50/p90/p95, Δ vs latina |
| `lab/ppocrv5/resource_cli.py` (novo) | Carga a frio, RSS e pico, latência e vazão do motor, modo auto × manual |
| `lab/ppocrv5/degradation_cli.py` (novo) | Experimento de pré-processamento por escrita, só em A+B, reconhecedor forçado, original como controle |
| `src/lens_next/recognition/ppocrv5/manifest.py` | `VALIDATION` preenchido com os estados medidos pelos critérios pré-registrados; `VALIDATION_SOURCE`; `LANGUAGE_LIMITS` (vi, ur, bn, lo) |
| `src/lens_next/capabilities.py` | `GET /api/v1/ocr/scripts` passa a devolver `language_limits` e `validation_source` (aditivo) |
| `tests/test_ppocrv5_units.py` | Teste: estados completos, reconhecedores manuais nunca "validados", limites por idioma coerentes |
| `docs/ai/language-coverage.md` | Matriz, resultados, paridade, limitações, custo, pré-processamento, reprodução |
| `docs/ai/model-registry.md`, `docs/api/endpoints.md`, `docs/index.md`, `lab/ppocrv5/README.md` | Achados e campos novos |
| `reports/ppocrv5/triage_C_20261104/report/`, `reports/ppocrv5/resources_20261104/`, `reports/ppocrv5/preproc_dev_20261104/` | Evidências versionadas |

Nenhum limiar do roteador, modelo, dependência, corpus ou resultado histórico foi alterado.

## 3. Achados

1. **Vietnamita não é suportado** pelo PP-OCRv5 mobile: o dicionário latino tem 6 de 96 letras com diacrítico (nenhum
   outro reconhecedor tem mais). CER 11,6–13,0%. Antes, o vietnamita estava implicitamente coberto pelo "latino".
2. **Bengali e laosiano saem como escrita "identificada" errada** (devanágari, tailandês), contrariando o ADR-0007,
   que dizia que escritas sem modelo saem `undetermined`. Escores na faixa de páginas legítimas; nenhum limiar
   separa os casos. Ficou declarado na API e na documentação; correção exige classificador visual.
3. **Urdu:** CER ~30% (troca de letras próprias por árabes). Persa: formas árabes de letras iguais (ك/ک, ي/ی).
4. **Roteamento automático não custa acurácia** (CER auto = manual em todas as escritas suportadas), mas custa
   latência (ver §4).

5. **Pré-processamento:** nenhuma binarização ajuda de forma consistente (Sauvola: hipótese rejeitada na
   confirmação). O autocontraste condicional do produto piora fotos de árabe (C: 16,3% com, 13,4% sem). Não alterado;
   pendência com fotos reais.

## 4. Resultados

Resumo (partição C, modo auto, CER limpa / foto): latina 0,7 / 0,8 · cirílica 0,1 / 0,2 · grega 0,4 / 0 · tailandesa
0,9 / 0 · tâmil 1,4 / 0 · CJK 2,9 / 2,1 · devanágari 2,2 / 1,3 · coreana 0 / 8,8 · télugo 5,1 / 5,1 · árabe 10,7 / 16,3.
Estados: `validated` latina, cirílica, grega, tailandesa, tâmil; `limited` CJK, devanágari, coreana, télugo, árabe;
`not_validated` en e eslav (só manuais). Comparação com a linha de base latina na mesma condição: cirílica, grega,
tailandesa e tâmil empatam (Δ ≤ 0,7 p.p.); árabe fica 10–15 p.p. acima. O motor anterior (PP-OCRv6) tinha CER de
81–100% nas escritas não latinas. Custo: carga a frio 0,47 s; pico de 490 MB com 10 reconhecedores; p50/p95 de
1,36/3,64 s em auto e 0,57/1,53 s com escrita forçada; 38,5 e 86,6 páginas/min.

Detalhes: [language-coverage.md](../../ai/language-coverage.md) §3 (resultados), §6 (custo), §7 (pré-processamento).

## 5. Testes executados

| Comando (runtime oficial) | Resultado |
|---|---|
| `python -m pytest -q -p no:cacheprovider` antes | 154 passam, 1 falha preexistente |
| `python -m pytest -q -p no:cacheprovider` depois | **155 passam** (1 teste novo), mesma falha preexistente (`test_handwriting_detector.py::test_manuscrito_misturado_com_impresso_na_mesma_pagina`, fora deste escopo) |
| `lab/ppocrv5/report_cli.py` sobre `triage_C_20261104/results.json` | relatório gerado |
| `lab/ppocrv5/resource_cli.py` auto e manual (C limpa) | 69 e 59 páginas, 0 falhas |
| `lab/ppocrv5/degradation_cli.py` (A+B; depois C só para a hipótese) | 206 + 32 páginas, 0 falhas |
| `lab/ppocrv5/autocontrast_check.py` | 180 páginas foto |

## 6. Pendências e limitações

- **Nenhuma validação com documentos impressos reais** em escritas não latinas: o projeto não tem esse corpus.
  Estrutura necessária: imagens reais por escrita com transcrição humana em `corpus/printed/<escrita>/` (imagem +
  `.txt` UTF-8 NFC, uma linha por linha visual, ordem lógica). Rodar `eval_cli.py`/`report_cli.py` sobre ele.
- **Amostras sintéticas pequenas:** tâmil e télugo com 1 página, grego e coreano com 2. Ampliar a partição antes de
  tratar "validada" como definitivo.
- **Paridade ONNX × Paddle nativo** pendente: requer runtime nativo dedicado autorizado (regra de runtime único).
- **Detecção:** sem caixas anotadas; só o proxy de contagem de linhas. Escrita vertical não medida.
- **Bengali/laosiano:** precisam de classificador visual de escrita ou modelos dedicados.
- **Autocontraste em fotos de árabe:** medir com fotos reais e decidir a regra (ver cobertura §7).
- **Latência do modo automático** (2,4× a escrita forçada): candidata a otimização da sondagem, sem mexer em limiares
  sem nova calibração em A e confirmação em C.
- ADR-0001 a ADR-0006 continuam ausentes do repositório.

## 7. Estado final do Git
