param(
    # Pasta do venv/dist/work. Caminho curto de propósito: torch estoura o limite de 260 caracteres do Windows
    # quando o venv fica dentro desta pasta. Padrão: %USERPROFILE%\tatuai-build, ou a pasta tatuai-build da
    # Área de Trabalho (ao lado de "LENS NEXT(vfinal)") se a primeira não existir.
    [string]$BuildDir = "",
    # Pasta src do LENS NEXT (contém lens_next\). Padrão: "LENS NEXT(vfinal)\src" ao lado deste projeto.
    [string]$LensSrc = "",
    # Pesos PP-OCRv5 a embutir. Padrão: LENS_NEXT_MODELS ou %USERPROFILE%\.tatuai\lens-next\models.
    [string]$LensModels = "",
    # Baixa os pesos PP-OCRv5 (HuggingFace, SHA256 conferido) se ainda não estiverem em -LensModels.
    [switch]$InstallModels,
    [switch]$NoShortcut
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
# Pasta de trabalho = primeira pasta acima que contém "LENS NEXT(vfinal)" (área de trabalho ou repositório clonado).
$workspace = $null
$dir = Split-Path -Parent $root
while ($dir) {
    if (Test-Path (Join-Path $dir "LENS NEXT(vfinal)\src\lens_next")) { $workspace = $dir; break }
    $parent = Split-Path -Parent $dir
    if (-not $parent -or $parent -eq $dir) { break }
    $dir = $parent
}
if (-not $workspace) { $workspace = Split-Path -Parent (Split-Path -Parent $root) }

# Roda um comando nativo só pelo código de saída. No PowerShell 5.1, redirecionar o stderr de um .exe com
# $ErrorActionPreference = "Stop" interrompe o script na primeira linha de erro (ex.: import que falha num PC novo).
function Invoke-Quiet([scriptblock]$command) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $out = & $command 2>$null; return @{ ok = ($LASTEXITCODE -eq 0); out = $out } }
    finally { $ErrorActionPreference = $previous }
}

function Find-Python312 {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
        (Join-Path $env:ProgramFiles "Python312\python.exe")
    )
    foreach ($c in $candidates) { if (Test-Path $c) { return $c } }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $r = Invoke-Quiet { py -3.12 -c "import sys; print(sys.executable)" }
        if ($r.ok -and $r.out -and (Test-Path "$($r.out)".Trim())) { return "$($r.out)".Trim() }
    }
    return $null
}

if (-not $BuildDir) {
    $BuildDir = Join-Path $env:USERPROFILE "tatuai-build"
    $sibling = Join-Path $workspace "tatuai-build"
    if (-not (Test-Path $BuildDir) -and (Test-Path $sibling)) { $BuildDir = $sibling }
}
$build = $BuildDir
$python = Join-Path $build "venv\Scripts\python.exe"

if (-not $LensSrc) { $LensSrc = Join-Path $workspace "LENS NEXT(vfinal)\src" }
if (-not (Test-Path (Join-Path $LensSrc "lens_next\__init__.py"))) {
    throw "lens_next não encontrado em '$LensSrc'. Use -LensSrc <pasta src do LENS NEXT>."
}
if (-not $LensModels) {
    $LensModels = if ($env:LENS_NEXT_MODELS) { $env:LENS_NEXT_MODELS } else { Join-Path $env:USERPROFILE ".tatuai\lens-next\models" }
}

if (-not (Test-Path $python)) {
    $base = Find-Python312
    if (-not $base) { throw "Python 3.12 não encontrado. Instale com: winget install Python.Python.3.12 (ou rode instalar.ps1)." }
    New-Item -ItemType Directory -Force $build | Out-Null
    & $base -m venv (Join-Path $build "venv")
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o venv de build em $build" }
}
# Dependências do build: reinstala o que faltar (venv novo ou instalação interrompida).
if (-not (Invoke-Quiet { & $python -c "import torch, torchvision, easyocr, fastapi, uvicorn, cv2, fitz, PIL, PyInstaller" }).ok) {
    & $python -m pip install --upgrade pip
    # Mesmas versões do build testado (torch 2.15.0 CPU + requirements-build.lock.txt).
    & $python -m pip install "torch==2.15.0+cpu" "torchvision==0.29.2+cpu" --index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar o torch (CPU)" }
    $lock = Join-Path $root "requirements-build.lock.txt"
    if (Test-Path $lock) { & $python -m pip install -r $lock } else { & $python -m pip install -r requirements-web.txt pyinstaller }
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências do build" }
}

# Motores do LENS NEXT: PP-OCRv5 (onnxruntime) e RapidOCR (reserva), nas versões fixadas no lock do LENS NEXT.
$lensLock = Join-Path (Split-Path -Parent $LensSrc) "requirements.lock.txt"
if (-not (Invoke-Quiet { & $python -c "import rapidocr, onnxruntime, pyclipper, yaml, pydantic" }).ok) {
    & $python -m pip install -r requirements-lens.txt -c $lensLock
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências do LENS NEXT" }
}

# Modelos do EasyOCR (pt+en) vão dentro do executável: nada é baixado no primeiro uso.
$models = Join-Path $build "easyocr_models"
if (-not (Test-Path (Join-Path $models "model\latin_g2.pth"))) {
    $env:EASYOCR_MODULE_PATH = $models
    & $python -c "import easyocr; easyocr.Reader(['pt', 'en'], gpu=False, verbose=False)"
    Remove-Item Env:EASYOCR_MODULE_PATH
}

# Pesos PP-OCRv5 (detector, orientação, 12 reconhecedores por escrita) conferidos por SHA256 antes de embutir.
if ($InstallModels -and -not (Test-Path (Join-Path $LensModels "PP-OCRv5_mobile_det\inference.onnx"))) {
    Write-Host "Baixando os pesos PP-OCRv5 para $LensModels (cerca de 116 MB)..."
    $env:PYTHONPATH = "$LensSrc"
    & $python -m lens_next --models "$LensModels" models install
    $code = $LASTEXITCODE
    Remove-Item Env:PYTHONPATH
    if ($code -ne 0) { Write-Warning "Download dos pesos PP-OCRv5 falhou (código $code); o executável usará o RapidOCR." }
}
$lensArgs = @()
if (Test-Path (Join-Path $LensModels "PP-OCRv5_mobile_det\inference.onnx")) {
    $env:PYTHONPATH = "$LensSrc"
    & $python -c "import sys; from pathlib import Path; from lens_next.recognition.ppocrv5.store import ModelStore; from lens_next.recognition.ppocrv5.manifest import MODELS; s=ModelStore(Path(sys.argv[1])); bad=[m for m in MODELS if s.quick_status(m).present and not s.verify(m).verified]; print('Pesos LENS com SHA256 divergente:', bad) if bad else None; sys.exit(1 if bad else 0)" "$LensModels"
    if ($LASTEXITCODE -ne 0) { throw "Pesos PP-OCRv5 corrompidos em $LensModels" }
    Remove-Item Env:PYTHONPATH
    $lensArgs += "--add-data", "$LensModels;lens_models"
} else {
    Write-Warning "Pesos PP-OCRv5 não encontrados em ${LensModels} - o executável usará RapidOCR (e EasyOCR) como motor."
}

# Runtime do Visual C++ junto do torch: roda em PCs sem o Redistributable instalado.
$vcArgs = @()
# Lista completa do VC++ 2015-2022: o torch_cpu.dll do torch 2.15 importa vcruntime140_threads.dll, que falta num
# Windows limpo (achado no teste do Windows Sandbox: "Error loading torch\lib\shm.dll or one of its dependencies").
foreach ($dll in "vcruntime140.dll", "vcruntime140_1.dll", "vcruntime140_threads.dll", "msvcp140.dll", "msvcp140_1.dll",
                 "msvcp140_2.dll", "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll", "concrt140.dll", "vcomp140.dll") {
    $src = Join-Path $env:WINDIR "System32\$dll"
    if (Test-Path $src) {
        $vcArgs += "--add-binary", "$src;.", "--add-binary", "$src;torch\lib"
    }
}

& $python -m PyInstaller tatuai_launcher.py `
    --name TatuaiOCR `
    --noconfirm `
    --onedir `
    --windowed `
    --paths $root `
    --paths $LensSrc `
    --distpath (Join-Path $build "dist") `
    --workpath (Join-Path $build "work") `
    --specpath $build `
    --add-data "$root\web\static;web\static" `
    --add-data "$models;easyocr_models" `
    --collect-all easyocr `
    --collect-all torchvision `
    --collect-all pymupdf `
    --collect-all rapidocr `
    --collect-submodules uvicorn `
    --collect-submodules ocr_engine `
    --collect-submodules camera `
    --collect-submodules lens_next.recognition `
    --collect-submodules lens_next.preprocessing `
    --collect-submodules lens_next.layout `
    --collect-submodules lens_next.language `
    --collect-submodules lens_next.quality `
    --collect-submodules lens_next.detection `
    --collect-submodules lens_next.contracts `
    --hidden-import lens_next.postprocess `
    --hidden-import lens_next.postprocess.deterministic `
    --hidden-import lens_next.config `
    --hidden-import lens_next.paths `
    --hidden-import PIL.ImageTk `
    --hidden-import web.api `
    --hidden-import multipart `
    --exclude-module paddleocr `
    --exclude-module paddle `
    --exclude-module transformers `
    --exclude-module pytest `
    --exclude-module tests `
    @lensArgs `
    @vcArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }

$exe = Join-Path $build "dist\TatuaiOCR\TatuaiOCR.exe"
if (-not $NoShortcut) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $desktop "TATUAI OCR.lnk"))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = Split-Path $exe
    $shortcut.Save()
    Write-Host "Atalho criado na Area de Trabalho: TATUAI OCR"
}

Write-Host ""
Write-Host "Executavel: $exe"
