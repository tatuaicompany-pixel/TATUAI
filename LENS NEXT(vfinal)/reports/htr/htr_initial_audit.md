# Auditoria inicial — estado real do projeto antes do HTR

Data: 2026-11-01 · Verificado diretamente no código e no ambiente, não a partir de relatórios anteriores.

## 1. Estrutura e execução

| Item | Estado verificado |
|---|---|
| Python exigido | `>=3.12,<3.13` (`pyproject.toml`) |
| Ponto de entrada | `python -m lens_next serve` / `check` (`src/lens_next/__main__.py`) |
| Inicializador | `launcher/Start-LensNext.ps1`, acionado pelo atalho `LENS_NEXT` |
| Runtime de inferência | **ONNX Runtime 1.31.1**. Não há PyTorch nem TensorFlow no ambiente fixado |
| Dependências de visão | `opencv-python-headless`, `pillow`, `numpy`, `pypdfium2`, `rapidocr` |

## 2. OCR existente

- Único motor registrado: `src/lens_next/recognition/engines/rapidocr_engine.py`.
- Implementação: **RapidOCR** executando **PP-OCRv6 small em ONNX** — `PP-OCRv6_det_small.onnx`,
  `PP-OCRv6_rec_small.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx`, incluídos no pacote `rapidocr`.
- **PaddleOCR não está instalado.** PP-OCR é a família de modelos; RapidOCR é o executor ONNX. Não
  confundir: a presença de RapidOCR não disponibiliza todos os modelos PP-OCR.
- Maturidade declarada: `provisional` (não promovido). `text_score=0`: nenhuma linha é descartada
  por confiança baixa.
- Idiomas declarados no adaptador: 17, incluindo `pt`.
- Dispositivo: **CPU apenas** (`devices=("cpu",)`).

## 3. HTR

- **Nenhum motor de manuscrito.** `recognition/engines/` contém apenas o adaptador RapidOCR.
- Capacidade `htr` existe no catálogo (`capabilities.py`) com estado `NOT_INSTALLED`.
- O orquestrador roteia a capacidade quando há região, e o resultado fica `no_engine` com a
  limitação explícita. Esse é o comportamento correto e **não foi alterado**.
- Detector de manuscrito: `handwriting-strokes/1` (etapa 2), heurístico e provisório.
- Não há pré-processamento especializado para manuscrito na aplicação.

## 4. Instrumentos de medição

- `lab/metrics.py` — CER, WER, Exact Match, piso de charset, protocolo `lnx-bench-1`.
  **Inspecionado e validado nesta etapa**: 17 testes, incluindo comparação contra implementação
  ingênua em 400 pares aleatórios. Acrescentado `align_ops` (operações do alinhamento) para a
  análise de erros, com teste provando que a contagem coincide com `align`.
- `docs/research/R-002` — pesquisa de candidatos já existente; conclui que não havia modelo HTR de
  português com pesos e licença comercial declarada, e classifica HTR como `BLOCKED_DATA`.

## 5. Git

`git status --short`: 7 arquivos modificados e os diretórios novos das etapas 1–3.
`git diff --check`: limpo. Nenhuma alteração foi revertida ou apagada.

## 6. Testes

No ambiente isolado disponível (sem FastAPI e sem o motor real): **72 aprovados, 7 ignorados**
(os ignorados dependem de corpus local). LAB: **37 aprovados**.
`tests/test_api.py` e `tests/test_engine_real.py` **não puderam ser executados** aqui: exigem
FastAPI e os pesos ONNX, presentes apenas no venv Windows do projeto.

## 7. Conclusão

Implementado e operacional: OCR impresso por PP-OCRv6 small em ONNX; orquestrador por região;
detector heurístico de manuscrito; métricas de avaliação.
Não implementado: reconhecimento de manuscrito, pré-processamento especializado, adaptador HTR.
Impedimento de ambiente: sem acesso a PyPI no ambiente de análise, nenhum motor pôde ser executado
aqui; a baseline exige execução no venv da aplicação.
