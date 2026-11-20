# Fase 7 — Guia de execução no Windows

O ambiente de análise não tem acesso a PyPI nem aos servidores de pesos (ver
`phase7_environment_audit.md`): `pypi.org`, `paddleocr.bj.bcebos.com` e `huggingface.co` não
resolvem. Por isso **nenhum modelo foi executado aqui** e nada foi simulado. Os comandos abaixo
executam o benchmark na sua máquina.

## 1. Auditoria do ambiente (não instala nada)

```powershell
cd "$env:USERPROFILE\OneDrive\Área de Trabalho\LENS NEXT"
& "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe" lab\htr\env_audit_cli.py --out reports\htr
```

Leia o veredito no fim de `reports/htr/phase7_environment_audit.md` antes de prosseguir.

## 2. Baseline atual — não exige instalação nenhuma

```powershell
& "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe" lab\htr\run_cli.py `
    --corpus "<pasta do HTR_CORPUS>" `
    --engines ppocr-current ppocr-current+linecrops `
    --variants original grayscale sauvola otsu clahe autocontrast `
    --out reports\htr
```

Isto já responde três das perguntas da Fase 7 sem instalar nada: quanto do erro vem da segmentação
(página inteira × recortes), qual pré-processamento ajuda de fato, e qual é a referência de
comparação.

## 3. Candidatos PP-OCRv5 — ambiente separado

**Não instale PaddleOCR no venv da aplicação.** O LAB tem ambiente próprio, por decisão do
`lab/README.md`. Crie-o fora do OneDrive:

```powershell
py -3.12 -m venv "$env:USERPROFILE\LENS_NEXT_lab\.venv-lab"
& "$env:USERPROFILE\LENS_NEXT_lab\.venv-lab\Scripts\python.exe" -m pip install `
    paddlepaddle paddleocr pillow numpy psutil pytest
```

A primeira execução baixa os pesos dos modelos nomeados. Se a máquina estiver sem rede, baixe-os
antes num computador com acesso e aponte o cache do PaddleX para a pasta copiada
(`PADDLE_PDX_MODEL_SOURCE` / `~/.paddlex/official_models`).

```powershell
& "$env:USERPROFILE\LENS_NEXT_lab\.venv-lab\Scripts\python.exe" lab\htr\run_cli.py `
    --corpus "<pasta do HTR_CORPUS>" `
    --engines ppocr-v5-server ppocr-v5-mobile ppocr-v5-latin-mobile ppocr-v6-medium `
              ppocr-v5-server+linecrops `
    --variants original grayscale `
    --out reports\htr
```

Um candidato que não puder rodar aparece como `INDISPONÍVEL` com o motivo, e não entra no ranking.

## 4. O que mandar de volta

`reports/htr/htr_benchmark.json` e `htr_benchmark.csv`. Com eles eu faço a Fase H: ranking por CER
estrito, comparação por idioma, comparação página × recortes, impacto do pré-processamento e as
três recomendações independentes.
