<#
.SYNOPSIS
  Starts Tatu_Whisper inside TATU/EduTrack: backend (FastAPI, which mounts /api/v1/whisper) + frontend (Vite),
  waits for the real health endpoints and opens the browser with the captioning sidebar open.
  -Stop ends ONLY the processes this launcher started (recorded with their start time).
  -Silent writes to the log instead of showing dialogs (automation).
.NOTES
  Real values discovered in the project: backend http://127.0.0.1:8000 (uvicorn), API /api/v1,
  frontend http://localhost:5173 (frontend/vite.config.ts). Runtime state/logs: %LOCALAPPDATA%\TatuWhisper.
#>
param(
  [switch]$Stop,
  [switch]$NoBrowser,
  [switch]$Silent,
  [string]$EduTrackDir = $env:TATU_EDUTRACK_DIR
)
$ErrorActionPreference = "Stop"
$TW = Split-Path -Parent $PSScriptRoot
if (-not $EduTrackDir) { $EduTrackDir = Join-Path (Split-Path -Parent $TW) "EduTrack" }
$Backend = Join-Path $EduTrackDir "backend"
$Frontend = Join-Path $EduTrackDir "frontend"
$ApiHealth = "http://127.0.0.1:8000/api/v1/health"
$WhisperHealth = "http://127.0.0.1:8000/api/v1/whisper/health"
$WebUrl = "http://localhost:5173"
$Run = Join-Path $env:LOCALAPPDATA "TatuWhisper"
New-Item -ItemType Directory -Force $Run | Out-Null
$Log = Join-Path $Run "launcher.log"

function Write-Log([string]$m) { Add-Content -Path $Log -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $m) -Encoding utf8 }
function Show-Message([string]$text, [string]$kind = "Information") {
  Write-Log "$kind`: $text"
  if (-not $Silent -and [Environment]::UserInteractive) {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($text, "Tatu_Whisper", "OK", $kind)
  }
}
function Test-Url([string]$url) {
  try { return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { return $false }
}
function Test-Port([int]$port) {
  return [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}
function Save-Pid([string]$name, $proc) {
  "$($proc.Id)|$($proc.StartTime.Ticks)" | Set-Content -Path (Join-Path $Run "$name.pid") -Encoding ascii
}
function Stop-Owned([string]$name) {
  $file = Join-Path $Run "$name.pid"
  if (-not (Test-Path $file)) { return $false }
  $id, $ticks = (Get-Content $file -Raw).Trim() -split "\|"
  $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
  $stopped = $false
  if ($p -and $p.StartTime.Ticks -eq [long]$ticks) {  # same process we started, not a reused PID
    & taskkill.exe /PID $id /T /F | Out-Null
    $stopped = $true
  }
  Remove-Item $file -Force
  return $stopped
}

# Returns $null when ready, or @(message, kind) on failure. Never shows dialogs (the caller does, unlocked).
function Start-All {
  Write-Log "start: TW=$TW EduTrack=$EduTrackDir"
  if (-not (Test-Path (Join-Path $Backend "app\main.py"))) {
    return @("EduTrack não encontrado em:`n$EduTrackDir`n`nDefina a variável TATU_EDUTRACK_DIR com a pasta do EduTrack.", "Error")
  }
  if (-not (Test-Path (Join-Path $Backend "app\integrations\tatu_whisper.py"))) {
    return @(("A pasta do EduTrack em`n$EduTrackDir`nainda não contém a integração do Tatu_Whisper " +
      "(as alterações do EduTrack ainda não foram mescladas nesta pasta).`n`nNenhum servidor foi iniciado."), "Warning")
  }
  $env:TATU_WHISPER_DIR = $TW
  $script:backendProc = $null

  # ---------------------------------------------------------------- backend
  if (Test-Url $WhisperHealth) {
    Write-Log "backend already running with Tatu_Whisper"
  } elseif (Test-Url $ApiHealth) {
    return @(("O servidor do EduTrack já está em execução em 127.0.0.1:8000, mas sem o módulo Tatu_Whisper " +
      "(iniciado antes da instalação ou de outra pasta).`n`nEncerre esse servidor e abra o atalho novamente. " +
      "Nenhum segundo servidor foi iniciado."), "Warning")
  } elseif (Test-Port 8000) {
    return @("A porta 8000 está ocupada por outro programa. Libere-a e abra o atalho novamente.", "Error")
  } else {
    $py = Join-Path $Backend ".venv\Scripts\python.exe"
    if (-not (Test-Path $py)) {
      Write-Log "creating backend venv"
      & py -3.12 -m venv (Join-Path $Backend ".venv")
      if (-not (Test-Path $py)) { return @("Não foi possível criar o ambiente Python (é necessário o Python 3.12: py -3.12).", "Error") }
    }
    & $py -c "import fastapi, uvicorn, sqlalchemy, pydantic_settings, httpx, multipart, jwt, bcrypt, email_validator" 2>$null
    if ($LASTEXITCODE -ne 0) {
      Write-Log "installing missing backend dependencies (requirements.txt)"
      & $py -m pip install --disable-pip-version-check -q -r (Join-Path $Backend "requirements.txt") 2>&1 | ForEach-Object { Write-Log "pip: $_" }
      if ($LASTEXITCODE -ne 0) { return @("Falha ao instalar as dependências do backend (veja $Log).", "Error") }
    }
    $script:backendProc = Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
      -WorkingDirectory $Backend -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $Run "backend.out.log") -RedirectStandardError (Join-Path $Run "backend.err.log")
    Save-Pid "backend" $script:backendProc
    Write-Log "backend started pid=$($script:backendProc.Id)"
  }

  # ---------------------------------------------------------------- frontend
  if (Test-Url $WebUrl) {
    Write-Log "frontend already running"
  } elseif (Test-Port 5173) {
    return @("A porta 5173 está ocupada por outro programa. Libere-a e abra o atalho novamente.", "Error")
  } else {
    if (-not (Test-Path (Join-Path $Frontend "node_modules\.bin\vite.cmd"))) {
      Write-Log "installing frontend dependencies"
      Push-Location $Frontend; & npm.cmd ci --no-audit --no-fund | Out-Null; $code = $LASTEXITCODE; Pop-Location
      if ($code -ne 0) { return @("Falha ao instalar as dependências do frontend (npm ci).", "Error") }
    }
    $f = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--port", "5173", "--strictPort" `
      -WorkingDirectory $Frontend -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $Run "frontend.out.log") -RedirectStandardError (Join-Path $Run "frontend.err.log")
    Save-Pid "frontend" $f
    Write-Log "frontend started pid=$($f.Id)"
  }

  # ---------------------------------------------------------------- wait for real availability
  $deadline = (Get-Date).AddSeconds(90)
  while ((Get-Date) -lt $deadline) {
    $okB = Test-Url $WhisperHealth
    if ($okB -and (Test-Url $WebUrl)) { Write-Log "ready"; return $null }
    if (-not $okB -and (Test-Url $ApiHealth)) {  # app is up but the module was not mounted: it never will be
      return @(("O EduTrack iniciou, mas não carregou o módulo Tatu_Whisper (pasta não encontrada).`n" +
        "Defina TATU_WHISPER_DIR com a pasta do Tatu_Whisper. Logs: $Run"), "Error")
    }
    if ($script:backendProc -and $script:backendProc.HasExited) {
      $err = Get-Content (Join-Path $Run "backend.err.log") -Tail 6 -ErrorAction SilentlyContinue | Out-String
      return @("O backend parou ao iniciar.`n`n$err", "Error")
    }
    Start-Sleep -Milliseconds 700
  }
  return @("O Tatu_Whisper não respondeu em 90 s.`nBackend: $WhisperHealth`nFrontend: $WebUrl`nLogs: $Run", "Error")
}

if ($Stop) {
  $b = Stop-Owned "backend"; $f = Stop-Owned "frontend"
  $msg = if ($b -or $f) { "Tatu_Whisper encerrado (processos iniciados pelo atalho)." } else { "Nada para encerrar: o atalho não iniciou nenhum processo em execução." }
  Show-Message $msg
  exit 0
}

$mutex = New-Object System.Threading.Mutex($false, "Local\TatuWhisperLauncher")
if (-not $mutex.WaitOne(0)) { Show-Message "O Tatu_Whisper já está sendo iniciado. Aguarde alguns segundos."; exit 0 }
try {
  $failure = Start-All
} catch {
  $failure = @("Falha ao iniciar o Tatu_Whisper: $($_.Exception.Message)`nLogs: $Run", "Error")
} finally {
  $mutex.ReleaseMutex() | Out-Null  # released before any dialog: a pending message never blocks the next launch
}
if ($failure) { Show-Message $failure[0] $failure[1]; exit 1 }
if (-not $NoBrowser) { Start-Process "$WebUrl/?whisper=open" }
exit 0
