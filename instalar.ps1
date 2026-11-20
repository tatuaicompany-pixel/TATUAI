<#
.SYNOPSIS
  Instala o TATUAI num Windows 10/11 x64 a partir do repositório clonado.

  1. Python 3.12 e Node.js (via winget, só se faltarem)
  2. Executável TatuaiOCR (modo visual): venv de build, pesos PP-OCRv5 (HuggingFace, SHA256 conferido),
     PyInstaller e atalho "TATUAI OCR" na Área de Trabalho
  3. Modo auditivo: EduTrack (venv, banco, matérias, administrador, SECRET_KEY) + site (npm ci)
     + chave da Groq do Tatu_Whisper (opcional, gravada em .env que o Git ignora)

.EXAMPLE
  instalar.bat                      (ou: powershell -ExecutionPolicy Bypass -File instalar.ps1)
  instalar.ps1 -SemAuditivo         só o modo visual
  instalar.ps1 -SemExecutavel       só o modo auditivo
#>
param(
    [switch]$SemAuditivo,
    [switch]$SemExecutavel,
    [switch]$SemAtalho,
    # Sem perguntas (teste automático): o administrador do EduTrack vem de ADMIN_EMAIL/ADMIN_PASSWORD e a
    # chave da Groq de GROQ_API_KEY; o que faltar fica para depois.
    [switch]$NaoInterativo,
    # Pasta do build (venv + executável). Padrão: %USERPROFILE%\tatuai-build (caminho curto: o torch
    # estoura o limite de 260 caracteres do Windows em pastas profundas).
    [string]$BuildDir = ""
)

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$ocr = Join-Path $repo "tatuai-ocr"
$edu = Join-Path $repo "EduTrack"
$whisper = Join-Path $repo "Tatu_Whisper"
if (-not $BuildDir) { $BuildDir = Join-Path $env:USERPROFILE "tatuai-build" }

function Step([string]$m) { Write-Host ""; Write-Host "==> $m" -ForegroundColor Cyan }
function Ok([string]$m) { Write-Host "    OK  $m" -ForegroundColor Green }
function Warn([string]$m) { Write-Host "    !!  $m" -ForegroundColor Yellow }
function Have([string]$cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
$Interativo = [Environment]::UserInteractive -and -not $NaoInterativo
$ProgressPreference = "SilentlyContinue"  # a barra de progresso do Invoke-WebRequest deixa o download 10x mais lento
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Download-Run([string]$url, [string]$file, [string]$exe, [string]$arguments) {
    $path = Join-Path $env:TEMP $file
    Write-Host "    baixando $url ..."
    Invoke-WebRequest -Uri $url -OutFile $path -UseBasicParsing
    $p = Start-Process -FilePath $exe -ArgumentList $arguments.Replace("{file}", "`"$path`"") -Wait -PassThru
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "Instalação de $file falhou (código $($p.ExitCode))." }
    Remove-Item $path -ErrorAction SilentlyContinue
    Refresh-Path
}
# Pelo winget quando existir; senão (Windows Sandbox, Windows sem a Microsoft Store), direto do site oficial.
function Install-Python312 {
    if (Have winget) {
        Write-Host "    instalando Python 3.12 pelo winget..."
        winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements --silent --disable-interactivity
        Refresh-Path
        if (Find-Python312) { return }
    }
    Download-Run "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" "python-3.12.10-amd64.exe" `
        "{file}" "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0"
}
function Install-NodeLts {
    if (Have winget) {
        Write-Host "    instalando Node.js LTS pelo winget (o Windows pode pedir permissão de administrador)..."
        winget install --id OpenJS.NodeJS.LTS -e --accept-package-agreements --accept-source-agreements --silent --disable-interactivity
        Refresh-Path
        if (Find-Npm) { return }
    }
    $index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json" -UseBasicParsing
    $lts = $index | Where-Object { $_.lts } | Select-Object -First 1
    $msi = "node-$($lts.version)-x64.msi"
    Download-Run "https://nodejs.org/dist/$($lts.version)/$msi" $msi "msiexec.exe" "/i {file} /qn /norestart"
}
# Roda um comando nativo só pelo código de saída. No PowerShell 5.1, redirecionar o stderr de um .exe com
# $ErrorActionPreference = "Stop" interrompe o script na primeira linha de erro (ex.: import que falha).
function Invoke-Quiet([scriptblock]$command) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $out = & $command 2>$null; return @{ ok = ($LASTEXITCODE -eq 0); out = $out } }
    finally { $ErrorActionPreference = $previous }
}
function Find-Python312 {
    foreach ($c in @((Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
                     (Join-Path $env:ProgramFiles "Python312\python.exe"))) {
        if (Test-Path $c) { return $c }
    }
    if (Have py) {
        $r = Invoke-Quiet { py -3.12 -c "import sys; print(sys.executable)" }
        if ($r.ok -and $r.out -and (Test-Path "$($r.out)".Trim())) { return "$($r.out)".Trim() }
    }
    return $null
}
function Find-Npm {
    $cmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, (Join-Path $env:LOCALAPPDATA "Programs"))) {
        if ($base -and (Test-Path (Join-Path $base "nodejs\npm.cmd"))) { return (Join-Path $base "nodejs\npm.cmd") }
    }
    return $null
}
function Read-Secret([string]$prompt) {
    $secure = Read-Host -Prompt $prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

# ------------------------------------------------------------------ verificações
Step "Conferindo o computador"
if (-not [Environment]::Is64BitOperatingSystem) { throw "O TATUAI precisa do Windows 64 bits." }
if ([Environment]::OSVersion.Version.Major -lt 10) { throw "O TATUAI precisa do Windows 10 ou 11." }
foreach ($p in @($ocr, (Join-Path $repo "LENS NEXT(vfinal)\src\lens_next"))) {
    if (-not (Test-Path $p)) { throw "Pasta não encontrada: $p. Rode este instalador na raiz do repositório clonado." }
}
Ok "Windows $([Environment]::OSVersion.Version) 64 bits; repositório em $repo"

# ------------------------------------------------------------------ Python e Node
Step "Python 3.12"
$py = Find-Python312
if (-not $py) { Install-Python312; $py = Find-Python312 }
if (-not $py) { throw "Python 3.12 não foi encontrado depois da instalação. Instale pelo python.org e rode de novo." }
Ok $py

if (-not $SemAuditivo) {
    Step "Node.js (site do EduTrack)"
    $npm = Find-Npm
    if (-not $npm) { Install-NodeLts; $npm = Find-Npm }
    if (-not $npm) { throw "Node.js não foi encontrado depois da instalação. Instale pelo nodejs.org (LTS) e rode de novo." }
    $env:Path = (Split-Path $npm) + ";" + $env:Path
    Ok $npm
}

# ------------------------------------------------------------------ modo visual: executável
if (-not $SemExecutavel) {
    Step "Executável TatuaiOCR (modo visual) — a primeira vez baixa ~1,5 GB e leva de 10 a 30 min"
    $buildArgs = @{ BuildDir = $BuildDir; InstallModels = $true }
    if ($SemAtalho) { $buildArgs.NoShortcut = $true }
    & (Join-Path $ocr "build-exe.ps1") @buildArgs
    $exe = Join-Path $BuildDir "dist\TatuaiOCR\TatuaiOCR.exe"
    if (-not (Test-Path $exe)) { throw "O build terminou sem gerar $exe" }
    Ok $exe
}

# ------------------------------------------------------------------ modo auditivo: EduTrack + Tatu_Whisper
if (-not $SemAuditivo) {
    Step "EduTrack (servidor das legendas)"
    $backend = Join-Path $edu "backend"
    $venvPy = Join-Path $backend ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        if (-not (Invoke-Quiet { & $venvPy -c "import fastapi" }).ok) {  # venv copiado de outro PC: não funciona aqui
            $old = Join-Path $backend (".venv.antigo-" + (Get-Date -Format "yyyyMMddHHmmss"))
            Rename-Item (Join-Path $backend ".venv") $old
            Warn "venv antigo do EduTrack não funcionava; guardado em $old"
        }
    }
    if (-not (Test-Path $venvPy)) {
        & $py -m venv (Join-Path $backend ".venv")
        if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o venv do EduTrack." }
    }
    & $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $backend "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências do EduTrack." }

    $envFile = Join-Path $backend ".env"
    if (-not (Test-Path $envFile)) {
        $bytes = New-Object byte[] 48
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $secret = [Convert]::ToBase64String($bytes)
        "SECRET_KEY=$secret`nDATABASE_URL=sqlite:///./edutrack.db`n" | Set-Content -Path $envFile -Encoding ascii -NoNewline
        Ok "SECRET_KEY gerada em backend\.env (fora do Git)"
    }

    Push-Location $backend
    try {
        & $venvPy -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o banco do EduTrack (alembic)." }
        & $venvPy -m app.seed.subjects
        if ($LASTEXITCODE -ne 0) { throw "Falha ao cadastrar as matérias do EduTrack." }
        $check = Invoke-Quiet { & $venvPy -c "from sqlalchemy import select; from app.db.session import SessionLocal; from app.models import User; db=SessionLocal(); print(bool(db.scalar(select(User).where(User.role=='admin'))))" }
        if ("$($check.out)".Trim() -ne "True") {
            if ($env:ADMIN_EMAIL -and $env:ADMIN_PASSWORD) {
                & $venvPy -m app.seed.admin --email $env:ADMIN_EMAIL --name "Administrador"
                if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o administrador do EduTrack." }
            } elseif ($Interativo) {
                Write-Host "    Crie o administrador do EduTrack (é o login das legendas)."
                $email = Read-Host -Prompt "    E-mail do administrador"
                $env:ADMIN_PASSWORD = Read-Secret "    Senha do administrador (não aparece ao digitar)"
                & $venvPy -m app.seed.admin --email $email --name "Administrador"
                $code = $LASTEXITCODE
                Remove-Item Env:ADMIN_PASSWORD
                if ($code -ne 0) { throw "Falha ao criar o administrador do EduTrack." }
            } else {
                Warn "Sem administrador: depois rode  EduTrack\backend\.venv\Scripts\python.exe -m app.seed.admin --email voce@exemplo.com --password ..."
            }
        } else { Ok "administrador do EduTrack já existe" }
    } finally { Pop-Location }

    Step "Site do EduTrack (npm ci)"
    Push-Location (Join-Path $edu "frontend")
    try {
        & $npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm ci falhou no EduTrack\frontend." }
    } finally { Pop-Location }
    Ok "dependências do site instaladas"

    Step "Chave da Groq (transcrição das legendas)"
    $whisperEnv = Join-Path $whisper "backend\.env"
    $hasKey = (Test-Path $whisperEnv) -and ((Get-Content $whisperEnv) -match "^GROQ_API_KEY=\S+")
    if ($hasKey -or $env:GROQ_API_KEY) {
        Ok "já configurada"
    } elseif ($Interativo) {
        $key = Read-Secret "    Cole a chave da Groq (gsk_...) ou deixe vazio para colocar depois"
        if ($key) {
            $lines = Get-Content (Join-Path $whisper "backend\.env.example") | ForEach-Object {
                if ($_ -match "^GROQ_API_KEY=") { "GROQ_API_KEY=$key" } else { $_ }
            }
            $lines | Set-Content -Path $whisperEnv -Encoding utf8
            Ok "gravada em Tatu_Whisper\backend\.env (fora do Git)"
        } else {
            Warn "Sem chave: depois, nas legendas, Configurações -> Configurações de Inteligência Artificial."
        }
    }

    # O executável fica fora do repositório: diz a ele onde estão o Tatu_Whisper e o EduTrack.
    [Environment]::SetEnvironmentVariable("TATU_WHISPER_DIR", $whisper, "User")
    [Environment]::SetEnvironmentVariable("TATU_EDUTRACK_DIR", $edu, "User")
    Ok "TATU_WHISPER_DIR e TATU_EDUTRACK_DIR definidas para o seu usuário"
}

Step "Pronto"
if (-not $SemExecutavel) { Write-Host "    Abra o atalho 'TATUAI OCR' na Área de Trabalho (ou $BuildDir\dist\TatuaiOCR\TatuaiOCR.exe)." }
if (-not $SemAuditivo) { Write-Host "    No TATUAI, 'Deficiente auditivo' abre as legendas no navegador." }
