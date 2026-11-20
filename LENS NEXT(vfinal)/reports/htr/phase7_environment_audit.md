# Auditoria de ambiente — Fase 7

Gerado em 2026-11-01T18:17:05.321424+00:00 por `lab/htr/env_audit_cli.py`. Nenhuma dependência foi instalada ou alterada.

## 1. Projeto e atalho

- Diretório real do projeto: `C:\Users\sandr\OneDrive\Área de Trabalho\LENS NEXT`
- Caminho contém caractere não-ASCII: **sim**
- Atalho encontrado: `C:\Users\sandr\OneDrive\Área de Trabalho\LENS_NEXT.lnk`
- Destino do atalho: `C:\Windows\System32\wscript.exe` "C:\Users\sandr\OneDrive\Área de Trabalho\LENS NEXT\launcher\lens-next.vbs"
- Working directory do atalho: `C:\Users\sandr\OneDrive\Área de Trabalho\LENS NEXT`
- Working directory coincide com o projeto: **sim**
- Commit Git: `c268d257511b0371a606e3e2fd5eb638052cb526`

O atalho é um lançador (`wscript.exe` + `launcher/lens-next.vbs`), não a pasta do projeto. Todas as alterações da Fase 7 foram feitas no diretório de trabalho acima.

## 2. Interpretadores

| item | runtime da aplicação | runtime Paddle |
|---|---|---|
| executável | `C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe` | `C:\Users\sandr\LENS_ZERO_runtime\venv-paddle312\Scripts\python.exe` |
| Python | 3.12.10 | 3.12.10 |
| dentro de venv | sim | sim |
| paddleocr | ausente | 3.7.0 |
| paddlepaddle | ausente | 3.3.1 |
| paddlex | ausente | 3.7.2 |
| rapidocr | 3.10.0 | ausente |
| onnxruntime | 1.31.1 | ausente |

O runtime Paddle é **separado** do venv da aplicação. Nada do LAB foi instalado no venv de produção; o runtime Paddle já existia na máquina e foi reutilizado sem instalação de pacotes.

## 3. Hardware e sistema

- RAM total: **15.69 GB** · disponível na auditoria: **4.04 GB** · swap usado: 4.3 GB
- Núcleos lógicos: 12
- ONNX Runtime providers: ['AzureExecutionProvider', 'CPUExecutionProvider']
- Disco livre: 615.3 GB de 930.1 GB
- `nvidia-smi`: presente · NVIDIA GeForce MX550, 2048 MiB, 610.60
- Paddle device: `cpu` · CUDA compilado: False

## 4. Conectividade

| host | DNS/443 |
|---|---|
| `pypi.org` | resolve |
| `paddleocr.bj.bcebos.com` | resolve |
| `huggingface.co` | resolve |
| `github.com` | resolve |

A conectividade foi medida nesta execução; ela contradiz o relatório anterior, que registrava ausência de rede. O ambiente atual tem rede e baixou pesos do Hugging Face.

## 5. Modelos no cache local

| modelo | tamanho | arquivos | pesos | inference.json |
|---|---:|---:|---|---|
| `latin_PP-OCRv5_mobile_rec` | 7.8 MB | 15 | sim | sim |
| `PP-OCRv5_mobile_det` | 4.7 MB | 15 | sim | sim |
| `PP-OCRv5_server_det` | 84.3 MB | 15 | sim | sim |
| `PP-OCRv5_server_rec` | 81.3 MB | 15 | sim | sim |
| `PP-OCRv6_medium_det` | 59.4 MB | 13 | sim | sim |
| `PP-OCRv6_medium_rec` | 73.3 MB | 13 | sim | sim |
| `PP-OCRv6_small_det` | 9.6 MB | 13 | sim | sim |
| `PP-OCRv6_small_rec` | 20.5 MB | 13 | sim | sim |

Cache: `C:\Users\sandr\OneDrive\Área de Trabalho\LENS NEXT\.lab_runtime\paddlex_cache\official_models`. Os pesos ficam **fora do Git** (`.gitignore`), dentro do workspace, porque o sandbox só permite escrita no workspace.

## 6. Limitações medidas e contornos aplicados

| limitação | evidência | contorno |
|---|---|---|
| caminho não-ASCII | `paddle_inference.create_predictor` falhou com `json.exception.parse_error` sob `Área de Trabalho` | cache apontado para o caminho curto 8.3, todo ASCII |
| DACL de `tempfile.mkdtemp` | `WinError 5` ao extrair pesos em diretório temporário | `mkdtemp` substituído por criação com DACL herdada |
| oneDNN no Paddle 3.3.1 | `ConvertPirAttribute2RuntimeAttribute not support` no detector | `FLAGS_use_mkldnn=0` e `enable_mkldnn=False` |
| lote de reconhecimento 8 | inferência de uma imagem levou 2060 s; lote 1 levou 23–35 s | `text_recognition_batch_size=1` |

## 7. Veredito

- **Baseline ONNX (`ppocr-current`)**: executável.
- **PaddleOCR executável** no runtime separado: paddleocr 3.7.0 / paddlepaddle 3.3.1, device `cpu`.
- **8 modelos** no cache local: latin_PP-OCRv5_mobile_rec, PP-OCRv5_mobile_det, PP-OCRv5_server_det, PP-OCRv5_server_rec, PP-OCRv6_medium_det, PP-OCRv6_medium_rec, PP-OCRv6_small_det, PP-OCRv6_small_rec.
- O OCR de produção **não foi alterado**: nenhum arquivo de `src/`, `frontend/` ou `launcher/` foi modificado pela Fase 7.

## 8. Consequência para a Fase 7

- A baseline `ppocr-current` roda no venv da aplicação (ONNX Runtime).
- Os candidatos PP-OCRv5/v6 rodam no runtime Paddle separado; o runtime é registrado em cada resultado.
- Nenhum resultado é simulado: modelo que não carregar é marcado `UNAVAILABLE` com o motivo no `phase7_benchmark.json`.

## 9. Comandos de reprodução

```powershell
# auditoria (não instala nada)
& 'C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe' lab\htr\env_audit_cli.py --out reports\htr

# baseline, no venv da aplicação
& 'C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe' lab\htr\phase7_cli.py --corpus "<HTR_CORPUS>" --engines ppocr-current ppocr-current+linecrops --variants original --out reports\htr\phase7_runs\app_baseline

# candidatos, no runtime Paddle
& 'C:\Users\sandr\LENS_ZERO_runtime\venv-paddle312\Scripts\python.exe' lab\htr\phase7_cli.py --corpus "<HTR_CORPUS>" --engines ppocr-v5-server ppocr-v5-mobile ppocr-v5-latin-mobile ppocr-v6-medium --variants original --out reports\htr\phase7_runs\paddle_core
```
