# Revisão textual pós-OCR por LLM (Groq)

- **Escopo:** camada opcional que revisa o texto JÁ reconhecido pelo OCR, com a API Groq. Fonte canônica de como ela
  decide, envia, valida e registra. Decisão de produto e privacidade: [ADR-0008](../architecture/decisions/ADR-0008-revisao-llm-groq-sob-demanda.md).
- **Atualizado em:** 2026-11-12
- **Código:** `src/lens_next/postprocess/llm/` (módulo), `src/lens_next/llm_review.py` (integração no LENS NEXT),
  `standalone/postprocessor/` (executável independente), `lab/llm_postprocess/` (benchmark).

## 1. Princípio

O TATU'AI LENS **reconhece** (motor local PP-OCRv5, inalterado). A Groq **auxilia na revisão** do texto. O sistema
**valida** cada alteração localmente. O usuário recebe o texto preservado e aprimorado. Nenhuma imagem é enviada; o
LLM nunca faz OCR e nunca devolve um texto reescrito — só propostas pontuais `original → corrigido`.

```text
imagem → pré-processamento → motor OCR (PP-OCRv5, local) → text.raw → text.processed (determinístico)
   └─ [sob demanda, com consentimento] análise local → decisão → Groq → validação → text.llm_corrected
```

## 2. Módulos (`src/lens_next/postprocess/llm/`)

| Arquivo | Responsabilidade |
|---|---|
| `config.py` | `GroqConfig.from_env()`: variáveis `GROQ_*`, validação (https obrigatório), chave nunca em `repr`/logs |
| `secret_store.py` | Cofre local da chave cifrado com DPAPI do Windows (`%USERPROFILE%\.tatuai\lens-next\secrets\groq_api_key.dpapi`) |
| `text_analyzer.py` | Análise local: palavras suspeitas (regras), conteúdo protegido, trechos e proveniência (`native`/`ocr`/`derived`) |
| `correction_strategy.py` | Decisão `none`/`selective`/`contextual`, janelas e lotes dentro do limite de tokens e de requisições |
| `prompts.py` | Instruções versionadas ao LLM (revisor, não autor) |
| `groq_client.py` | Cliente HTTP (biblioteca padrão): tempo limite, novas tentativas, `Retry-After`, erros classificados |
| `correction_validator.py` | Validação independente de cada proposta (evidências) + verificação global de integridade |
| `text_corrector.py` | `GroqTextPostProcessor`: orquestra tudo, aplica só o aceito, fallback e auditoria |
| `schemas.py` | `Segment`, `CorrectionRecord`, `PostProcessResult` (`lens.llm-correction/1`), esquema JSON exigido do LLM |

Nenhuma dependência de execução nova: `urllib`, `ssl`, `ctypes` (DPAPI) e `pydantic` (já no lock).

## 3. Análise local e decisão

Regras de alta precisão (sem dicionário embarcado), em `RULE_LABELS`: dígito dentro/no fim da palavra (`s1stema`,
`Federa1`), mistura de alfabetos, símbolo espúrio, maiúscula isolada, cedilha impossível, terminação sem til
(`-çao`), terminações típicas de confusão (`-menlo`, `-êncla`, `rn` inicial), `ll`/letra triplicada, dois acentos,
palavra longa sem vogal, palavra longa demais e **baixa confiança do OCR** (linhas abaixo de 0,80 no LENS NEXT).

Conteúdo protegido: números, datas, valores, medidas, fórmulas, códigos, URLs, e-mails (nunca alterados), siglas e
nomes próprios (só com evidência local).

| Modo pedido | Decisão |
|---|---|
| `auto` (padrão) | `none` sem indícios; `contextual` se ≥ 15% das palavras são suspeitas ou ≥ metade dos trechos tem baixa confiança; senão `selective` |
| `selective` | só trechos com indícios (parágrafo; a frase, em parágrafos longos) |
| `contextual` | todos os trechos de OCR, em lotes |

Trechos `native` e `derived` nunca são enviados nem alterados.

## 4. Validação (evidence-validator/1)

Cada proposta é aceita só se: o original existe exatamente no trecho, em limite de palavra; tem ≤ 3 palavras e muda
no máximo 1 palavra na contagem; não toca conteúdo protegido; não cria/altera dígitos (dígito confundido com letra
pode ser trocado; no fim da palavra só **substituído**, nunca apagado); a edição é plausível como erro de OCR —
só espaços, só acentos, confusão visual (`l/t/i/1/f`, `rn/m`, `cl/d`, `0/o`, `c/e`, `5/s`…) ou edição mínima com
evidência local; palavras comuns válidas (`lei`, `final`…) só mudam com evidência local; separar palavras exige
evidência local. Ao final, a verificação global confere linhas, contagem de palavras e conteúdo protegido; se falhar,
**todas** as correções são descartadas. A confiança declarada pelo LLM é ignorada.

## 5. Campos e auditoria

`PostProcessResult`: `raw_text` (imutável), `corrected_text`, `final_text`, `correction_applied`,
`correction_details[]` (original, corrigido, posição, ocorrências, tipo, motivo do LLM, situação, código e motivo da
rejeição, classe de edição, evidências, mecanismo, modelo, data/hora), `correction_engine`, `correction_status`
(`disabled`, `not_configured`, `not_needed`, `applied`, `no_changes`, `all_rejected`, `partial`, `unavailable`),
`analysis`, `usage` (requisições, tokens, latência, custo se configurado), `requests[]`, hashes e versões.

No LENS NEXT (`lens.result/1.3`, aditivo): `text.llm_corrected`, `text.llm_status`, a transformação `llm-review`
(`deterministic: false`, `applied_to: llm_corrected`) e `llm_correction` (auditoria sem os textos completos).
`text.raw`, `text.processed`, páginas e linhas não mudam. Exportação: `GET /api/v1/jobs/{id}/export/txt?variant=llm`.

## 6. Configuração

| Variável | Padrão | Uso |
|---|---|---|
| `GROQ_API_KEY` | — | Chave (precede o cofre DPAPI). Nunca no código, no executável, em logs ou na interface web |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Se o modelo for recusado, consulta `/models` e usa o próximo de `PREFERRED_MODELS` |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | Só `https://` |
| `GROQ_ENABLED` | `true` | `false` desliga tudo (interruptor de emergência) |
| `GROQ_TIMEOUT` / `GROQ_MAX_RETRIES` / `GROQ_MAX_TOTAL_SECONDS` | 30 / 2 / 120 | Tempo por requisição, novas tentativas (429/5xx/rede), prazo total |
| `GROQ_MAX_INPUT_TOKENS` / `GROQ_MAX_COMPLETION_TOKENS` / `GROQ_MAX_REQUESTS` | 2000 / 2048 / 6 | Limites de tokens e de requisições por revisão |
| `GROQ_MAX_SEGMENT_CHARS` / `GROQ_MIN_SUSPICIOUS` / `GROQ_CONTEXTUAL_RATIO` / `GROQ_LOW_CONFIDENCE` | 700 / 1 / 0,15 / 0,80 | Estratégia de decisão |
| `GROQ_REQUIRE_LOCAL_EVIDENCE` | `false` | Modo estrito: toda correção exige regra local ou baixa confiança |
| `GROQ_FALLBACK` | `original` | `error` propaga a falha em vez de entregar o original |
| `GROQ_RESPONSE_FORMAT` | `auto` | `json_schema` estrito nos modelos que suportam; `json_object` nos demais |
| `GROQ_REASONING_EFFORT` | `low` | Só para `openai/gpt-oss-*` (vazio = não envia) |
| `GROQ_PROMPT_VERSION` | `DEFAULT_PROMPT_VERSION` de `prompts.py` | Versão das instruções ao LLM (`ocr-review-prompt/1` ou `/2`); a escolha do padrão está justificada na auditoria |
| `GROQ_PRICE_INPUT_PER_MTOK` / `GROQ_PRICE_OUTPUT_PER_MTOK` | — | Preço (US$/M tokens) para estimar custo |

No LENS NEXT, além disso: `[llm] enabled = false` (padrão) em `config/default.toml`, editável em
Configurações › Serviços remotos, e consentimento por documento (clique + confirmação).

## 7. Medição

Benchmark em [lab/llm_postprocess](../../lab/llm_postprocess/README.md): CER/WER contra referência (ground truth),
nunca contra a confiança do LLM. Resultados datados em `reports/llm_postprocess/`. Resumo em
[reports/audits/2026-11-12-revisao-llm-groq.md](../reports/audits/2026-11-12-revisao-llm-groq.md).

## 8. Limitações

- Sem dicionário: erros que formam palavras plausíveis (`manuscrilo`) só são vistos no modo contextual ou em linhas
  de baixa confiança. Regras específicas existem só para português; outros idiomas usam regras universais.
- O validador não sabe se a palavra corrigida existe: uma troca visualmente plausível e errada de uma palavra rara
  pode passar (palavras comuns estão protegidas). O benchmark mede isso.
- Envio remoto: exige internet e consentimento; o texto sai da máquina (só o texto, só sob demanda).
- Corpus de referência pequeno e sintético; a melhoria real com a Groq precisa de documentos reais com ground truth.
