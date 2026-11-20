# Instalação, inicialização e dependências

- **Escopo:** como preparar o ambiente, iniciar, encerrar e verificar o LENS NEXT no Windows 11.
- **Atualizado em:** 2026-11-04
- **Relacionados:** [runtime Python oficial](python-runtime.md) · [testes](testing.md) · [registro de modelos](../ai/model-registry.md)

## 1. Requisitos

- Windows 11, **Python 3.12.10 do venv oficial** (`%USERPROFILE%\.tatuai\lens-next\venv`). Qualquer outro interpretador
  é recusado por `serve`, `check`, pelo launcher e por `tools\lens-python.ps1`. Regra completa:
  [runtime Python oficial](python-runtime.md).
- Cerca de 122 MB para os 15 arquivos de pesos PP-OCRv5 (baixados uma vez, só da revisão fixada, com SHA256 conferido).
- Sem GPU obrigatória: o motor PP-OCRv5 roda em CPU (ONNX Runtime).

## 2. Ambiente (uma vez)

O venv fica **fora do OneDrive**, em `%USERPROFILE%\.tatuai\lens-next\venv`:

```powershell
cd "C:\Users\<usuário>\OneDrive\Área de Trabalho\LENS NEXT"
py -3.12 -m venv "$env:USERPROFILE\.tatuai\lens-next\venv"
& "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe" -m pip install -r requirements.lock.txt
```

`requirements.lock.txt` fixa todas as versões. A integração PP-OCRv5 **não adicionou nem alterou dependências**:
`opencv-python-headless`, `pyclipper` e `PyYAML` já estavam no lock, como dependências do `rapidocr`. Agora são
importados diretamente e por isso aparecem também em `pyproject.toml`, com as mesmas versões.

| Pacote | Versão | Uso no OCR |
|---|---|---|
| onnxruntime | 1.31.1 | Inferência dos modelos PP-OCRv5 (CPU) |
| opencv-python-headless | 5.0.0.93 | Pré e pós-processamento (detecção DB, recorte por perspectiva) |
| pyclipper | 1.4.0 | Expansão das caixas (unclip) do detector |
| PyYAML | 6.0.3 | Leitura do `inference.yml` oficial de cada modelo |
| numpy · pillow · pypdfium2 | 2.5.4 · 13.0.0 · 5.14.0 | Imagem e PDF |
| rapidocr | 3.10.0 | Motor reserva (PP-OCRv6 small) |
| fastapi · uvicorn · python-multipart | 0.162.0 · 0.54.0 · 0.0.33 | API local |

## 3. Iniciar e encerrar

- **Atalho oficial:** `LENS_NEXT` na Área de Trabalho. Para criar ou recriar, dê duplo clique em
  `launcher\instalar-atalho.vbs`. O atalho executa `launcher\Start-LensNext.ps1`, que:
  1. reaproveita uma instância já ativa;
  2. roda `python -m lens_next check` (Python 3.12, dependências, motores, permissão de escrita);
  3. roda `python -m lens_next models install` (confere o SHA256 dos pesos e baixa só o que falta; sem os pesos, o
     PP-OCRv6 assume);
  4. sobe o servidor sem console (`pythonw.exe`) numa porta livre (preferência 8765) e abre o navegador.
- **Atalho `LENS_NEXT_OCR`** (criado em 2026-11-04, ícone `launcher\lens-next-ocr.ico`, gerado de
  `branding\source\tatuai-logo-atalho-ocr.png`):
  - Local: `%USERPROFILE%\OneDrive\Área de Trabalho\LENS_NEXT_OCR.lnk` (pasta Desktop do Windows).
  - Destino: `C:\Windows\System32\wscript.exe "<projeto>\launcher\lens-next.vbs"`; iniciar em: raiz do projeto.
  - Cadeia: `lens-next.vbs` (sem janela) → `Start-LensNext.ps1` → valida o Python 3.12.10 do venv oficial →
    `check` → `models install` → `pythonw.exe -m lens_next serve` → espera `/api/v1/health` → abre o navegador.
  - Para criar ou recriar: `powershell -NoProfile -ExecutionPolicy Bypass -File launcher\criar-atalho-lens-next-ocr.ps1`.
    O script não duplica o atalho e recusa substituir um `LENS_NEXT_OCR.lnk` com outro destino (só com `-Force`,
    depois de conferir). Os atalhos `LENS_NEXT` e `LENS OCR` não são alterados por ele.
- **Encerrar:** `launcher\Stop-LensNext.ps1`, ou feche a interface. O servidor encerra sozinho depois de 5 minutos
  sem interface aberta e sem tarefas (`system.idle_shutdown_minutes`).
- **Linha de comando (desenvolvimento):**

```powershell
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
$env:PYTHONPATH = "src"
& $py -m lens_next check
& $py -m lens_next models status     # rápido (presença e tamanho)
& $py -m lens_next models verify     # SHA256 de todos os pesos
& $py -m lens_next serve --port 8765
```

## 4. Dados de execução

`%USERPROFILE%\.tatuai\lens-next\` contém `data\` (documentos, resultados, SQLite e configurações), `logs\`,
`run\server.json`, `models\` e `venv\`. A pasta pode ser sobreposta por `LENS_NEXT_HOME`, e os pesos por
`LENS_NEXT_MODELS`. A retenção padrão é de 7 dias para originais e 90 dias para resultados (`config/default.toml`).

## 5. Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "Python 3.12.10 é necessário" / "Ambiente virtual não oficial" | Execução com outro Python (3.14 global, venv temporário, `.venv` da raiz) | Use o atalho, `tools\lens-python.ps1` ou o `python.exe` do venv oficial ([regra](python-runtime.md)) |
| Interface mostra "PP-OCRv6" em vez de PP-OCRv5 | Pesos PP-OCRv5 ausentes ou corrompidos | `python -m lens_next models install` e veja `logs\models.out` |
| "Escrita indeterminada" | Escrita sem reconhecedor instalado, ou página só com números | Escolha a escrita manualmente e clique em "Reprocessar"; veja [cobertura](../ai/language-coverage.md) |
| Porta 8765 ocupada | Outra instância | O inicializador escolhe outra porta livre automaticamente |
