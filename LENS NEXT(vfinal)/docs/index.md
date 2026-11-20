# Documentação do LENS NEXT — índice

- **Atualizado em:** 2026-11-12
- Regra: cada fato tem um documento canônico. Os demais linkam para ele, sem duplicar.

| Documento | Conteúdo | Quando consultar |
|---|---|---|
| [architecture/pipeline.md](architecture/pipeline.md) | Etapas, módulos, pré-processamento, roteamento por escrita, rastreabilidade, desempenho | Antes de mexer em OCR, orquestração ou contratos |
| [architecture/decisions/](architecture/decisions/) | ADRs (ADR-0007: PP-OCRv5 via ONNX oficial) | Ao rever uma decisão de motor, runtime ou dependência |
| [ai/llm-postprocessing.md](ai/llm-postprocessing.md) | Revisão textual pós-OCR por LLM (Groq): decisão, validação, configuração `GROQ_*`, auditoria, limitações | Antes de mexer na revisão por LLM ou no TATUAI LENS PostProcessor |
| [architecture/decisions/ADR-0008-revisao-llm-groq-sob-demanda.md](architecture/decisions/ADR-0008-revisao-llm-groq-sob-demanda.md) | Por que a revisão por LLM é sob demanda, com consentimento por documento | Ao rever privacidade ou envio remoto |
| [../standalone/postprocessor/README.md](../standalone/postprocessor/README.md) | Executável independente `TATUAI_LENS_PostProcessor.exe`: uso e compilação | Ao usar ou recompilar o executável |
| [ai/model-registry.md](ai/model-registry.md) | Modelos, pesos, revisões, SHA256, licenças, comportamentos medidos dos modelos | Ao trocar, atualizar ou acrescentar um modelo |
| [ai/language-coverage.md](ai/language-coverage.md) | Matriz idioma × escrita × modelo × métrica; critérios de validação; limitações | Antes de afirmar suporte a qualquer idioma |
| [api/endpoints.md](api/endpoints.md) | Rotas HTTP v1, parâmetros, campos do resultado, erros | Ao integrar a interface ou outro cliente |
| [engineering/setup.md](engineering/setup.md) | Instalação, dependências e versões, inicialização, problemas comuns | Ao instalar, iniciar ou diagnosticar o ambiente |
| [engineering/testing.md](engineering/testing.md) | Suítes de teste, comandos, E2E da interface, resultados | Antes de declarar uma mudança concluída |
| [reports/](reports/) | Relatórios datados (auditorias, qualidade) — nunca sobrescritos | Para o histórico das decisões e medições |
| [reports/audits/2026-11-04-ocr-multilingue.md](reports/audits/2026-11-04-ocr-multilingue.md) | Auditoria e validação do OCR multiescrita: estado inicial, achados, resultados por idioma, pendências | Antes de retomar o trabalho multilíngue |
| [reports/audits/2026-11-12-revisao-llm-groq.md](reports/audits/2026-11-12-revisao-llm-groq.md) | Auditoria da revisão por LLM (Groq): preservação do OCR, testes, CER/WER antes × depois, segurança, executável | Antes de mudar a revisão por LLM ou de medir a Groq real |
| [research/](research/) | R-001 (lições do legado), R-002 (candidatos a motores) | Ao avaliar novas tecnologias |
| [../lab/README.md](../lab/README.md) · [../lab/ppocrv5/README.md](../lab/ppocrv5/README.md) | LAB separado da aplicação; protocolo `lnx-bench-1`; triagem PP-OCRv5 | Ao medir motores |

Lacunas conhecidas: os ADR-0001 a ADR-0006, citados no código, não estão no repositório. Também não estão
`AGENTS.md` e o documento "Claude Skills & Engineer Charter" (o Charter está disponível como skill do agente).
