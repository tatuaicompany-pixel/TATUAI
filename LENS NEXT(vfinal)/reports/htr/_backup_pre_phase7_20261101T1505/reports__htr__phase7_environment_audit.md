# Auditoria de ambiente — Fase 7

Gerado por `lab/htr/env_audit_cli.py`. Nenhuma dependência foi instalada ou alterada.

## Interpretador

- Executável: `C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe`
- Versão: **3.12.10**
- Plataforma: Windows-11-10.0.26200-SP0
- Dentro de venv: **sim**

## Pacotes

| pacote | versão |
|---|---|
| `paddleocr` | ausente |
| `paddlepaddle` | ausente |
| `paddlepaddle-gpu` | ausente |
| `rapidocr` | 3.10.0 |
| `onnxruntime` | 1.31.1 |
| `onnxruntime-gpu` | ausente |
| `opencv-python-headless` | 5.0.0.93 |
| `numpy` | 2.5.4 |
| `pillow` | 13.0.0 |
| `torch` | ausente |

## Modelos ONNX presentes (pacote `rapidocr`)

- `ch_ppocr_mobile_v2.0_cls_mobile.onnx` — 0.6 MB
- `PP-OCRv6_det_small.onnx` — 9.5 MB
- `PP-OCRv6_rec_small.onnx` — 20.3 MB

## Hardware

- RAM total: **15.7 GB** · disponível: 1.6 GB
- Núcleos lógicos: 12
- `nvidia-smi` no PATH: **sim**
- Provedores de execução do ONNX Runtime: ['AzureExecutionProvider', 'CPUExecutionProvider']

## Conectividade (necessária para baixar pesos PP-OCRv5)

- `pypi.org`: **resolve**
- `paddleocr.bj.bcebos.com`: **resolve**
- `huggingface.co`: **resolve**

## Veredito

- **PaddleOCR ausente**: os candidatos PP-OCRv5/v6 ficam `UNAVAILABLE`. A baseline ONNX atual independe disso.
- `rapidocr` presente: a baseline `ppocr-current` pode rodar.

