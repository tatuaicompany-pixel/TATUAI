# ADR-0008 — Revisão textual por LLM (Groq) posterior ao OCR, sob demanda

- **Status:** aceito · **Data:** 2026-11-12
- **Relacionados:** [llm-postprocessing.md](../../ai/llm-postprocessing.md) · [pipeline](../pipeline.md) · ADR-0006 (privacidade e rede)

## Contexto

Pedido: integrar a API Groq como camada inteligente de pós-processamento textual, sem substituir o motor OCR, sem
enviar imagens, preservando a transcrição original e com um executável independente. Conflito encontrado no
diagnóstico: o LENS NEXT promete que "nenhum documento é enviado para serviços externos" (README, ADR-0006) e só
prevê transmissão remota com consentimento explícito (tabela `remote_transmissions`, campos reservados
`text.llm_corrected`/`llm_status`).

## Decisão (escolhida pelo responsável do projeto em 2026-11-12: "Sob demanda")

1. A revisão **nunca** roda dentro do pipeline de OCR nem automaticamente. O OCR continua 100% local e offline.
2. Desligada por padrão (`[llm] enabled = false`). Ligada nas Configurações, ainda exige, **a cada documento**, um
   clique e a confirmação de um diálogo que explica o envio. A API exige `consent: true`.
3. Só o texto reconhecido é enviado; nunca a imagem ou o arquivo. A transmissão é registrada em
   `remote_transmissions` antes do envio, sem conteúdo documental.
4. O LLM propõe alterações pontuais; um validador local por evidências decide. O original sempre prevalece na dúvida.
5. O resultado entra em campos aditivos (`lens.result/1.3`): `text.llm_corrected`, `llm_correction`, transformação
   `llm-review`. Nada existente muda. Resultados reaproveitados do cache não herdam a revisão.
6. A chave nunca passa pela API local nem pela interface web: vem de `GROQ_API_KEY` ou do cofre DPAPI.
7. Módulo isolado (`postprocess/llm`) com cliente substituível: outro provedor pode entrar sem tocar no OCR.

## Alternativas rejeitadas

- **Etapa automática no pipeline (opt-in global):** enviaria todo documento suspeito sem decisão por documento e
  acoplaria o OCR à rede; rejeitada pelo responsável.
- **Somente o executável:** não aproveitaria os campos já reservados nem a confiança por linha do motor.

## Consequências

- O README passa a dizer: processamento local; revisão remota opcional, sob demanda, só de texto.
- Novas rotas: `GET /api/v1/llm/status`, `POST /api/v1/jobs/{id}/llm-review`; exportação `variant=llm`.
- Novo executável `TATUAI_LENS_PostProcessor.exe` para revisar texto avulso, com o mesmo módulo.
