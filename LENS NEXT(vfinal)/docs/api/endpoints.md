# API HTTP v1 — rotas, contratos e erros

- **Escopo:** rotas que a interface consome. A interface usa **somente** esta API. Só uma rota pode enviar dados
  para fora da máquina: `POST /jobs/{id}/llm-review` (texto reconhecido → Groq), desligada por padrão e com
  consentimento explícito por documento ([ADR-0008](../architecture/decisions/ADR-0008-revisao-llm-groq-sob-demanda.md)).
- **Atualizado em:** 2026-11-12 · **Código:** `src/lens_next/api/app.py`, `src/lens_next/contracts/`
- **Relacionados:** [pipeline](../architecture/pipeline.md)

## Proteções (api/security.py)

- O servidor escuta só em `127.0.0.1`. O cabeçalho `Host` só aceita `127.0.0.1:<porta>` e `localhost:<porta>`
  (proteção contra DNS rebinding).
- Pedidos de outros sites são bloqueados por `Sec-Fetch-Site`/`Origin`.
- Métodos com efeito (`POST`, `PUT`, `DELETE`) exigem o cabeçalho `X-Lens-Request: 1`.
- O tamanho do corpo é limitado por `limits.max_upload_mb` (padrão 50 MB).

## Rotas

| Método e rota | Uso | Resposta |
|---|---|---|
| `GET /api/v1/health` | Estado do servidor, do worker e do motor de OCR impresso | `{status, version, instance_id, checks}` |
| `GET /api/v1/acquisition/limits` | Formatos aceitos e limites | `{formats, accept, max_upload_mb, max_pages, max_image_megapixels}` |
| `GET /api/v1/ocr/scripts` | Escritas disponíveis para escolha manual, com estado de validação medido | ver abaixo |
| `POST /api/v1/jobs` | Cria uma leitura. `multipart/form-data`: `file` (obrigatório), `source` = `upload`\|`paste`\|`camera`, `script` = `auto` (padrão) ou chave de escrita. Cabeçalho opcional `Idempotency-Key` | `202` + `lens.job/1` |
| `POST /api/v1/jobs/{id}/reprocess` | Relê o **mesmo** original com outra escrita. Corpo JSON `{"script": "<chave>"\|"auto"}` | `202` + nova tarefa |
| `GET /api/v1/jobs/{id}` | Estado e etapas (consulta periódica da interface) | `lens.job/1` |
| `POST /api/v1/jobs/{id}/cancel` | Cancela (cooperativo, entre etapas e páginas) | `lens.job/1` |
| `GET /api/v1/jobs/{id}/result` | Resultado completo | `lens.result/1` |
| `GET /api/v1/jobs/{id}/pages/{n}/image` | Prévia da página `n` (1-based) no referencial das coordenadas | `image/png` |
| `GET /api/v1/jobs/{id}/export/{fmt}?variant=processed\|raw\|llm` | Exportação `txt`, `json` ou `docx` (`llm` = texto revisado, só `txt`) | arquivo (`Content-Disposition: attachment`) |
| `GET /api/v1/llm/status` | Estado da revisão por LLM: `setting_enabled`, `env_enabled`, `key_configured`, `key_source`, `model`, `available`, `reason`, `privacy` (nunca a chave) | JSON |
| `POST /api/v1/jobs/{id}/llm-review` | Revisão por LLM (Groq) sob demanda. Corpo `{"consent": true, "mode": "auto"\|"selective"\|"contextual"\|null}`. Registra a transmissão antes do envio | `200` + `lens.result/1` com `text.llm_corrected`, `text.llm_status`, `llm_correction` |
| `GET /api/v1/history` · `DELETE /api/v1/history[/{id}]` | Histórico local | — |
| `GET /api/v1/capabilities` | Capacidades e motores instalados | `lens.capabilities/1` |
| `GET/PUT /api/v1/settings` | Configurações editáveis | — |
| `GET /api/v1/diagnostics` | Hardware, memória, motores, latências recentes | — |
| `POST /api/v1/system/heartbeat` · `POST /api/v1/system/shutdown` | Ciclo de vida (interface aberta / encerrar) | — |

### `GET /api/v1/ocr/scripts`

```json
{
  "engine_id": "ppocrv5-mobile", "manual_selection": true, "method": "probe-ctc/1",
  "options": [
    {"key": "auto", "label": "Automática (recomendado)", "available": true, ...},
    {"key": "latin", "label": "Latina", "available": true, "languages": "português, espanhol, …",
     "model_id": "latin_PP-OCRv5_mobile_rec", "validation": "validated|limited|not_validated",
     "validation_detail": "…", "note": ""}
  ],
  "unsupported": [{"script": "Hebrew", "label": "Hebraica"}, ...],
  "language_limits": [{"language": "vi", "label": "Vietnamita", "recognizer": "latin",
                       "status": "unsupported|not_validated|misidentified", "detail": "…"}, ...],
  "validation_source": "reports/ppocrv5/triage_C_20261104 (…)"
}
```

`validation` vem de medição (`VALIDATION` no manifesto). `language_limits` lista idiomas que o fornecedor associa a um
reconhecedor mas cujo resultado medido não permite anunciá-los, e escritas sem modelo que um reconhecedor vizinho lê
como se fossem dele (ver [language-coverage.md §5](../ai/language-coverage.md#5-limitações-conhecidas-medidas)).

Chaves de escrita: `latin`, `en`, `cjk`, `korean`, `cyrillic`, `eslav`, `greek`, `arabic`, `devanagari`,
`tamil`, `telugu`, `thai`. Uma escrita indisponível ou desconhecida em `script` é rejeitada com `422
invalid_option` (`details.allowed` lista as válidas).

### Campos do resultado relevantes ao OCR multiescrita (`lens.result/1`, aditivos 1.2)

- `pages[].script_detection`: `{method, mode: auto|manual, status: identified|ambiguous|undetermined|no_text|manual,
  script, script_label, secondary[], candidates[{script, label, score, lines_won}], margin, probe_lines,
  informative_lines, lines_flipped, detail}`.
- `pages[].preprocessing`: `{method, rotation_degrees, orientation_status, orientation_confidence, steps[], detail}`.
- `pages[].engine_runs[]`: `{engine_id, engine_version, model_ids[] (modelos consultados), latency_ms,
  model_state: warm|cold, lines[]}`.
- `pages[].engine_runs[].lines[]`: `{id, text, confidence, bbox [x0,y0,x1,y1], polygon, uncertain, script,
  recognizer_id, direction: ltr|rtl}`. As coordenadas estão em pixels da prévia da página
  (`/pages/{n}/image`).
- `pages[].blocks[]`: `{id, kind, line_ids[], bbox, text}`. `text.raw` é o texto bruto do OCR e `text.processed`
  o texto com regras determinísticas. `warnings[]` inclui páginas sem texto e escrita ambígua ou indeterminada.

## Erros

Formato: `{"error": {"code": "...", "message": "mensagem para o usuário", "details": {...}}}`.

| HTTP | `code` | Quando |
|---|---|---|
| 413 | `document_too_large` | Arquivo acima de `max_upload_mb`, imagem acima do limite de megapixels ou PDF acima de `max_pdf_pages` |
| 415 | `unsupported_format` | Assinatura do arquivo não é PNG, JPG, BMP, TIFF, WEBP ou PDF |
| 422 | `invalid_document` | Arquivo vazio, corrompido ou truncado; PDF protegido por senha ou sem páginas; origem inválida |
| 422 | `invalid_option` | `script` indisponível ou desconhecida |
| 422 | `consent_required` | Revisão por LLM pedida sem `consent: true` |
| 409 | `llm_disabled` · `llm_not_configured` · `llm_config_invalid` | Revisão desligada nas configurações ou por `GROQ_ENABLED=false`; sem chave; variáveis `GROQ_*` inválidas |
| 422 | `invalid_request` | Parâmetros fora do esquema (validação da rota) |
| 404 | `not_found` | Tarefa, resultado, página ou original inexistente (ex.: removido pela retenção) |
| 409 | `conflict` · `cancelled` | Excluir tarefa em processamento; tarefa cancelada |
| 504 | `stage_timeout` | Etapa excedeu `processing.stage_timeout_seconds` |
| 500 | `engine_failure` | Nenhuma página pôde ser reconhecida |
| 403 | `host_not_allowed` e similares | Pedido de origem não permitida |
