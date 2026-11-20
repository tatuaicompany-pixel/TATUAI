# ADR-0007 — PP-OCRv5 mobile multiescrita como motor principal de OCR impresso, via ONNX oficial

- **Status:** aceito (provisório — motor `maturity=provisional` até benchmark em corpus impresso real e auditoria
  independente)
- **Data:** 2026-11-04
- **Decisor:** titular do projeto (pedido de implementação de 2026-11-04: "PaddleOCR PP-OCRv5 Small/Mobile como
  motor principal")
- **Relacionados:** [registro de modelos](../../ai/model-registry.md) · [pipeline](../pipeline.md) ·
  [cobertura medida](../../ai/language-coverage.md)

> Os ADR-0001 a ADR-0006 são citados no código (`api/app.py`, `paths.py`, `api/security.py`, `system/runtime.py`,
> `rapidocr_engine.py`), mas **não existem no repositório** em 2026-11-04. Esta numeração continua a sequência
> citada. A ausência deles é uma lacuna documental registrada no relatório de 2026-11-04.

## Contexto

- O motor anterior (RapidOCR · PP-OCRv6 small) usa um único reconhecedor. Na triagem sintética de 2026-11-04, ele
  falhou em escritas não latinas: CER de 0,82–1,00 em cirílico, árabe, devanágari, coreano, tailandês, tâmil e
  télugo. Ver [language-coverage.md](../../ai/language-coverage.md).
- O pedido exige o PP-OCRv5 Small/Mobile como motor principal, com a maior cobertura de escritas comprovada e
  roteamento automático por escrita.
- Restrições: execução 100% local, Python 3.12 / Windows 11, sem alterar versões de dependências sem necessidade,
  sem LLM e sem anunciar suporte não medido.

## Decisão

1. Usar os **ONNX oficiais** `PaddlePaddle/<modelo>_onnx` (Hugging Face, Apache-2.0) do PP-OCRv5 **mobile**: o
   detector, os 12 reconhecedores (principal CJK + 11 por escrita) e os classificadores de orientação de linha e de
   página. Revisão fixada por commit; SHA256 conferido no download e a cada início.
2. Executar com o **onnxruntime já presente** no lock, com pré e pós-processamento reimplementados a partir do
   `inference.yml` oficial (`recognition/ppocrv5/onnx_ops.py`). **Não** instalar o PaddlePaddle no venv da
   aplicação.
3. Identificar a escrita por **sondagem com os próprios reconhecedores** (probe-ctc/1), com escolha manual opcional
   na interface e na API.
4. Manter o PP-OCRv6 como **reserva** (prioridade 100), que assume se os pesos PP-OCRv5 faltarem.

## Alternativas consideradas

| Alternativa | Por que não |
|---|---|
| PaddlePaddle + PaddleOCR 3.x nativos no venv da aplicação | Runtime pesado (centenas de MB), contornos de Windows medidos na Fase 7 (caminho 8.3, oneDNN, temporários) e risco de conflito de versões no venv validado. Fica restrito ao LAB (`LENS_ZERO_runtime\venv-paddle312`) para medir paridade |
| RapidOCR com modelos multilíngues | Não oferece roteamento por escrita nem os 11 reconhecedores PP-OCRv5 com as revisões oficiais fixadas |
| Classificador visual de escrita dedicado | Não há classificador aberto, mantido e pré-treinado para estas escritas (R-002 §8). Treinar do zero está fora do escopo |
| PaddleOCR-VL (VLM) para escritas sem modelo | Não é OCR convencional e pode gerar texto ausente na imagem |

## Consequências

- Sem dependências novas. `opencv-python-headless`, `pyclipper` e `PyYAML` passam a ser importados diretamente, com
  as mesmas versões do lock.
- Download único de cerca de 122 MB de pesos, feito pelo inicializador. Sem eles, a aplicação continua funcionando
  com o PP-OCRv6.
- A fidelidade ao runtime nativo precisa ser **medida** (paridade ONNX × Paddle). O classificador de orientação de
  linha mostrou falsos 180° com confiança alta em escritas não latinas e por isso é usado só como sinal.
- Os limiares do roteador são heurísticos. Valem as medições em [language-coverage.md](../../ai/language-coverage.md)
  e a re-medição a cada mudança de modelo ou limiar.
- Hebraico, bengali, armênio, georgiano, ge'ez, khmer e laosiano continuam **sem suporte**: não existe reconhecedor
  convencional oficial para eles.
