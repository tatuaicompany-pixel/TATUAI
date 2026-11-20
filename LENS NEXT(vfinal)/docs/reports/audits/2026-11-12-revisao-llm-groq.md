# Auditoria — revisão textual pós-OCR por LLM (Groq) e executável independente

- **Data:** 2026-11-12 · **Escopo:** integração Groq, camada `postprocess/llm`, integração sob demanda no LENS NEXT,
  `TATUAI_LENS_PostProcessor.exe`, benchmark. **Decisão de produto:** [ADR-0008](../../architecture/decisions/ADR-0008-revisao-llm-groq-sob-demanda.md).
- **Máquina:** Windows 11 Pro 10.0.22631, Python 3.12.10 (venv oficial criado nesta data em
  `%USERPROFILE%\.tatuai\lens-next\venv` a partir de `requirements.lock.txt`; não existia nesta máquina).

## 1. Diagnóstico da arquitetura original

Motor principal PP-OCRv5 mobile via ONNX Runtime (12 reconhecedores por escrita) e reserva RapidOCR/PP-OCRv6 — não
EasyOCR/Tesseract (esses estão no legado `tatuai-ocr`). Pipeline em 7 etapas (`orchestrator/pipeline.py`), texto bruto
e processado separados com proveniência (`transformations`), contrato `lens.result/1` já reservando
`text.llm_corrected`/`llm_status`, tabela `remote_transmissions` com consentimento e regra de privacidade "nada sai
da máquina" (README, ADR-0006). Conflito apresentado ao responsável antes da mudança; decisão: **sob demanda**.

## 2. Preservação do motor OCR

Nenhum arquivo alterado em `recognition/`, `preprocessing/`, `acquisition/`, `layout/`, `quality/`, `detection/`,
`language/`, `orchestrator/execution.py`, `router.py`, `detectors.py` (conferido por data de modificação; git não
está instalado nesta máquina). Em `orchestrator/pipeline.py` só mudaram o texto de `llm_status` e a limpeza dos campos
de LLM ao reaproveitar o cache. Pesos, parâmetros, roteamento e impressão digital do cache inalterados; o OCR
continua offline. Linha de base antes de qualquer alteração: **136 passed, 8 skipped**; depois: os mesmos 136 + 145
novos passando.

## 3. Testes executados (saídas reais)

| Suíte | Resultado |
|---|---|
| `pytest -m "not engine"` (todo o projeto) | **281 passed, 8 skipped, 1 deselected** (81,5 s) |
| Somente camada LLM (`tests/test_llm_*.py`, 6 arquivos) | 145 passed (inclui o autoteste do `.exe` compilado) |
| `lab/tests` | 60 passed |
| Pulados (iguais à linha de base) | pesos PP-OCRv5 ausentes nesta máquina (1), corpus de manuscrito real ausente (7); `engine` desmarcado |

Todos os testes da Groq usam transporte simulado: nenhuma requisição real, nenhum crédito gasto.

## 4. CER/WER — antes × depois (corpus `llm-postprocess/pt-1`, 26 itens, referência manual)

| Provedor | Modo | CER OCR | CER final | WER OCR | WER final | Precisão | Revocação | Alterações indevidas |
|---|---|---|---|---|---|---|---|---|
| nenhum (linha de base) | — | 3,55% | 3,55% | 17,72% | 17,72% | — | 0% | 0 |
| simulação adversarial, validador v1 | seletivo | 3,55% | 0,37% | 17,72% | 2,11% | 100% | 88,1% | 0 |
| simulação adversarial, validador v1 | contextual | 3,55% | 0,31% | 17,72% | 2,11% | 95,1% | 92,9% | **2** (`final→finai`, `lei→lci`) |
| simulação adversarial, validador v3 (final) | seletivo | 3,55% | 0,18% | 17,72% | 0,84% | 100% | 95,2% | 0 |
| simulação adversarial, validador v3 (final) | contextual | 3,55% | 0,00% | 17,72% | 0,00% | 100% | 100% | 0 |
| **Groq real** (`openai/gpt-oss-120b`) | seletivo | 3,55% | **0,92%** | 17,72% | **4,64%** | **100%** | 73,8% | **0** |
| **Groq real** (`openai/gpt-oss-120b`) | contextual | 3,55% | **0,80%** | 17,72% | **3,80%** | **100%** | 78,6% | **0** |

Groq real (2026-11-12, `reports/llm_postprocess/2026-11-12-none-groq.{md,json}`; chave do cofre DPAPI):

| Modo | Requisições | Tokens | Latência média / máxima | Custo estimado* |
|---|---|---|---|---|
| seletivo | 19 (7 itens sem indício local não foram enviados) | 17.129 | 2,3 s / 7,4 s | US$ 0,003–0,010 no total (≈ US$ 0,0001–0,0005 por requisição) |
| contextual | 26 | 22.760 | 4,3 s / 7,2 s | US$ 0,003–0,014 no total (≈ US$ 0,0001–0,0005 por requisição) |

\* Preço da tabela de modelos da Groq em 2026-11-12: US$ 0,15/M tokens de entrada e US$ 0,60/M de saída. Esta
execução registrou só o total de tokens; a faixa vai de "tudo entrada" a "tudo saída". O benchmark passou a registrar
entrada e saída separadas.

O que a execução real mostrou:
- **O validador barrou duas alucinações da Groq:** `rnelhora → relação` (seletivo) e `rnelhora → relevância`
  (contextual); o correto era "melhora". Ambas rejeitadas por `edit_too_large`. Nenhuma alteração indevida passou e
  nenhum dos 6 itens corretos foi alterado.
- **Revocação limitada pela própria Groq, não pelo validador:** quase todas as faltas são acentos perdidos que o
  modelo não propôs (`editavel`, `deficiencia`, `responsavel`, `ultimo`, `continuo`, `horario`, `acadernica`), além de
  `manuscrilo` e `rnodo`/`signiflcativa` no contextual. O prompt atual ("na dúvida, não corrija") torna o modelo
  conservador. No seletivo, `pt18` não foi enviado (sem indício local), como previsto.
- Contextual corrige um pouco mais (33 × 31 palavras) com ~33% mais tokens e ~1,8× a latência.

### 4.1 Prompt v1 × v2 (2026-11-12, `reports/llm_postprocess/2026-11-12-pt-1+pt-2-none-groq-prompt1+2.{md,json}`)

O prompt v2 deixa explícito que palavra sem o acento obrigatório é erro de OCR, proíbe trocar por outra palavra e
pede a revisão de todas as palavras. Para não decidir no corpus usado no desenvolvimento, foi escrito um corpus de
validação separado (`pt-2`, 22 itens, com armadilhas: `secretaria`, `pais`, `publica` verbo, `Esta`, `design`)
ANTES de medir o v2. Os exemplos do prompt não aparecem em nenhum corpus.

| Corpus | Prompt | Modo | CER (OCR → final) | WER (OCR → final) | Precisão | Revocação | Indevidas | Tokens (entrada/saída) | Custo |
|---|---|---|---|---|---|---|---|---|---|
| pt-2 | v1 | seletivo | 3,67% → 2,17% | 20,73% → 12,80% | 100% | 38,2% | 0 | 8.566 (7.065/1.501) | US$ 0,0020 |
| pt-2 | v1 | contextual | 3,67% → 1,32% | 20,73% → 7,93% | 100% | 61,8% | 0 | 18.129 (15.225/2.904) | US$ 0,0040 |
| pt-2 | **v2** | seletivo | 3,67% → **1,60%** | 20,73% → **9,15%** | 100% | 55,9% | 0 | 11.423 (9.195/2.228) | US$ 0,0027 |
| pt-2 | **v2** | contextual | 3,67% → **0,38%** | 20,73% → **2,44%** | 100% | **88,2%** | 0 | 24.126 (19.911/4.215) | US$ 0,0055 |
| pt-1 | v1 | seletivo / contextual | 3,55% → 0,98% / 0,86% | 17,72% → 5,06% / 4,22% | 100% | 71,4% / 76,2% | 0 | 17.217 / 22.828 | US$ 0,0043 / 0,0055 |
| pt-1 | v2 | seletivo / contextual | 3,55% → 0,80% / 0,74% | 17,72% → 3,80% / 3,80% | 100% | 78,6% / 78,6% | 0 | 22.342 / 29.141 | US$ 0,0055 / 0,0068 |

Conclusões: o v2 é melhor em todas as combinações e não perdeu precisão; nenhuma armadilha foi alterada. **O v2
passou a ser o padrão** (`DEFAULT_PROMPT_VERSION`). A repetição do v1 no pt-1 variou ~0,06 p.p. de CER em relação à
primeira execução (variação entre execuções do LLM). O modo seletivo deixa de enviar itens sem indício local (12 de
22 no pt-2), por isso o contextual tem revocação bem maior, ao custo de ~2× tokens (~US$ 0,00025 por documento curto
no v2 contextual). O padrão continua seletivo, como pedido nos requisitos; o contextual é recomendado quando o custo
não importa. Custos calculados com US$ 0,15/M (entrada) e US$ 0,60/M (saída).

Leitura honesta:
- A "simulação adversarial" é um LLM fictício que propõe TODAS as correções verdadeiras e mais 19 alterações
  indevidas (sinônimos, números, nomes, palavras inventadas, trocas visuais plausíveis). Mede o **validador**, não a
  Groq: é um teto, não o desempenho esperado.
- A v1 aceitou 2 trocas visualmente plausíveis de palavras válidas; isso levou às regras "palavra comum só muda com
  evidência" e "dígito final só pode ser substituído" (v2/v3). O mesmo corpus foi usado para medir e para ajustar:
  há risco de sobreajuste, e os relatórios das três versões estão preservados em `reports/llm_postprocess/`.
- A Groq real foi medida uma vez, no mesmo corpus sintético (26 itens). É evidência de que a camada melhora CER/WER
  sem introduzir erros nesse conjunto, não de desempenho em documentos reais.

## 5. Segurança e privacidade

| Verificação | Resultado |
|---|---|
| Chave no código-fonte, testes, frontend, configuração | Nenhuma (teste `test_nenhuma_chave_groq_no_codigo_distribuido`) |
| Chave no executável | Nenhuma: `build.ps1` procura `gsk_…` e o valor de `GROQ_API_KEY` nos bytes do `.exe` |
| Chave em `repr`, `describe()`, exceções, `/llm/status`, registro de transmissões | Não aparece (testes dedicados) |
| Logs (`postprocessor.log`, `lens-next.log`) | Só contagens, tempos, modelo e códigos; 0 ocorrências de texto ou chave no log gerado |
| Transporte | Só `https://` (`GROQ_BASE_URL` http é recusada); TLS com o repositório de certificados do Windows |
| Chave no disco | Opcional, cifrada com DPAPI (escopo do usuário) |
| Envio remoto no LENS NEXT | Desligado por padrão; exige configuração + clique + diálogo de confirmação + `consent: true`; registrado antes do envio |
| Imagens | Nunca enviadas (o módulo só recebe texto) |

## 6. Executável

`dist\TATUAI_LENS_PostProcessor.exe` — arquivo único, sem console, 16,2 MB, PyInstaller 6.22.3, Python 3.12.10
embutido (não exige Python instalado). Autoteste do executável congelado: configuração, pipeline (3 correções
aceitas, número e valor protegidos), fallback, DPAPI e interface gráfica — todos ok. SHA-256 em
`dist\postprocessor-build.json`. Reprodutibilidade: dependências fixadas, `--clean`, `PYTHONHASHSEED=0`; o carimbo de
tempo do PE do Windows impede bytes idênticos entre compilações.

## 7. Limitações e pendências

1. Medir em documentos reais com ground truth (os dois corpora são sintéticos e pequenos). A melhoria de revocação
   por prompt (v2) já foi feita e validada no corpus separado pt-2 (§4.1).
2. Sem dicionário embarcado: erros que formam palavras plausíveis só aparecem no modo contextual ou em linhas de
   baixa confiança; regras específicas só para português.
3. Uma troca visualmente plausível de palavra rara válida ainda pode passar (palavras comuns estão protegidas).
4. A revisão é síncrona (até `GROQ_MAX_TOTAL_SECONDS`, 120 s) e uma por vez.
5. Motor OCR real não exercitado nesta máquina (pesos PP-OCRv5 não instalados); a preservação é demonstrada por
   ausência de alterações e pela suíte com o motor de teste.
