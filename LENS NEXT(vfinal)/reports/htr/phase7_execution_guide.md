# Fase 7 — Guia de execução no Windows (ambiente real)

Este guia substitui o anterior, que afirmava não haver rede. A auditoria medida em
`phase7_environment_audit.md` mostra o contrário: há rede, o PaddleOCR 3.7 roda em um runtime
separado e os pesos foram baixados e cacheados. Nada foi instalado no venv da aplicação.

## 1. Dois runtimes, de propósito

| runtime | executável | uso |
|---|---|---|
| aplicação | `C:\Users\sandr\.tatuai\lens-next\venv\Scripts\python.exe` | baseline `ppocr-current` (RapidOCR/ONNX) |
| Paddle | `C:\Users\sandr\LENS_ZERO_runtime\venv-paddle312\Scripts\python.exe` | candidatos PP-OCRv5/v6 (PaddleOCR 3.7.0 / PaddlePaddle 3.3.1, CPU) |

O runtime Paddle já existia na máquina e foi reutilizado sem instalação de pacotes. O cache de pesos
fica em `.lab_runtime/paddlex_cache` (fora do Git), porque o sandbox só permite escrita no workspace.

## 2. Contornos obrigatórios do runtime Paddle

O módulo `lab/htr/runtime_support.py` aplica, antes de importar `paddleocr`:

1. **Caminho curto 8.3** para o cache — o motor C++ do Paddle falha com `json.exception.parse_error`
   sob caminho com `Á`.
2. **`tempfile.mkdtemp` com DACL herdada** — sem isso a extração de pesos falha com `WinError 5`.
3. **oneDNN desativado** (`FLAGS_use_mkldnn=0`, `enable_mkldnn=False`) — o Paddle 3.3.1 falha no
   detector com `ConvertPirAttribute2RuntimeAttribute not support`.
4. **Lote de reconhecimento = 1** — lote 8 foi medido como patologicamente lento neste CPU.

Não remova esses contornos sem medir de novo.

## 3. Baseline (venv da aplicação)

```powershell
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
& $py lab\htr\phase7_cli.py --corpus "C:\Users\sandr\OneDrive\Área de Trabalho\HTR_CORPUS" `
    --engines ppocr-current `
    --variants original grayscale autocontrast clahe sauvola otsu `
    --out reports\htr\phase7_runs --run-id app_baseline_page

& $py lab\htr\phase7_cli.py --corpus "C:\Users\sandr\OneDrive\Área de Trabalho\HTR_CORPUS" `
    --engines "ppocr-current+linecrops" `
    --variants original `
    --out reports\htr\phase7_runs --run-id app_baseline_linecrops
```

## 4. Candidatos Paddle

```powershell
$pad = "C:\Users\sandr\LENS_ZERO_runtime\venv-paddle312\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"
& $pad lab\htr\phase7_cli.py --corpus "C:\Users\sandr\OneDrive\Área de Trabalho\HTR_CORPUS" `
    --engines ppocr-v5-server ppocr-v6-medium ppocr-v5-mobile ppocr-v5-latin-mobile ppocr-v6-small `
    --variants original `
    --out reports\htr\phase7_runs --run-id paddle_core
```

Se um modelo não carregar, ele aparece como `unavailable` no `results.json`; o benchmark continua.

### Recortes de linha (estratégia 2)

```powershell
& $pad lab\htr\phase7_cli.py --corpus "...\HTR_CORPUS" `
    --engines "ppocr-v5-latin-rec-only+linecrops" "ppocr-v5-server-rec-only+linecrops" `
              "ppocr-v6-medium-rec-only+linecrops" `
    --variants original --out reports\htr\phase7_runs --run-id paddle_linecrops
```

O envelope `+linecrops` usa o segmentador `handwriting-strokes/1` existente e envia cada recorte ao
reconhecedor; não há detecção nova dentro do recorte no caso `rec-only`.

### Subconjunto estratificado para pré-processamento

IDs fixos, escolhidos por idioma e por heterogeneidade visual, **não por desempenho**:

`8, 11, 18` (pt) · `10, 25` (en) · `17, 23` (es) · `24` (fr) · `1, 27` (unknown).

```powershell
& $pad lab\htr\phase7_cli.py --corpus "...\HTR_CORPUS" `
    --engines ppocr-v5-latin-mobile ppocr-v6-small ppocr-v5-mobile `
    --variants original grayscale autocontrast clahe sauvola otsu `
    --sample-ids 8 11 18 10 25 17 23 24 1 27 `
    --out reports\htr\phase7_runs --run-id paddle_preprocess_subset
```

O mesmo comando serve para `ppocr-v5-server` e `ppocr-v6-medium` com apenas
`--variants original grayscale clahe` (o Server é caro em CPU).

## 5. Agregação e relatórios

```powershell
& $py lab\htr\phase7_merge.py --runs reports\htr\phase7_runs --out reports\htr
```

Gera `phase7_benchmark.json`, `phase7_benchmark.csv`, `phase7_model_comparison.md`,
`phase7_language_matrix.md`, `phase7_error_analysis.md`,
`phase7_architecture_recommendation.md`, `phase7_per_image.md/.csv` e
`phase7_manual_review.csv`.

## 6. Testes

```powershell
& $py -m pytest lab\tests -q -p no:cacheprovider -p no:tmpdir
```

`-p no:tmpdir` usa a fixture de `lab/tests/conftest.py`, que cria temporários com DACL herdada
(o plugin padrão cria diretórios que o sandbox não consegue limpar).

## 7. O que não fazer

- Não instalar PaddleOCR no venv da aplicação.
- Não trocar o motor de produção nesta fase.
- Não alterar o ground truth.
- Não preencher resultado de modelo que não rodou.
- Não comparar CER de runtime ONNX com runtime Paddle como se fossem o mesmo caminho.
