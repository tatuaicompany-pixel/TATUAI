<#
.SYNOPSIS
  Compila TATUAI_LENS_PostProcessor.exe de forma reproduzível e verifica o resultado.

.DESCRIPTION
  1. Exige o runtime oficial (Python 3.12.10 do venv %USERPROFILE%\.tatuai\lens-next\venv).
  2. Instala as dependências de compilação fixadas (requirements-build.txt) nesse venv.
  3. Roda os testes da camada de revisão (API Groq simulada; nenhum crédito é gasto).
  4. Compila com PyInstaller (--clean, PYTHONHASHSEED=0) para <projeto>\dist.
  5. Confere que o executável não contém nenhuma chave (padrão gsk_ e o valor de GROQ_API_KEY, se definido).
  6. Executa o autoteste do .exe (--selftest) e grava SHA-256, tamanho e resultado em dist\postprocessor-build.json.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File standalone\postprocessor\build.ps1
#>
param([switch]$SkipTests, [switch]$SkipInstall)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$Py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
$Spec = Join-Path $PSScriptRoot "TATUAI_LENS_PostProcessor.spec"
$Dist = Join-Path $Root "dist"
$Work = Join-Path $Root "build\postprocessor"
$Exe = Join-Path $Dist "TATUAI_LENS_PostProcessor.exe"
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONHASHSEED = "0"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

Step "Runtime oficial"
if (-not (Test-Path $Py)) { throw "Venv oficial ausente: $Py (veja docs/engineering/setup.md)." }
$version = & $Py -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($version -ne "3.12.10") { throw "Python 3.12.10 é necessário (encontrado $version)." }
Write-Host "Python $version em $Py"

if (-not $SkipInstall) {
  Step "Dependências de compilação (fixadas)"
  & $Py -m pip install --disable-pip-version-check -q -r (Join-Path $PSScriptRoot "requirements-build.txt")
  if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências de compilação." }
}

Push-Location $Root
try {
  if (-not $SkipTests) {
    Step "Testes da camada de revisão (API simulada)"
    & $Py -X utf8 -m pytest -q -p no:cacheprovider --basetemp "$env:TEMP\lens_pytest_build" `
      tests/test_llm_groq_client.py tests/test_llm_text_analyzer.py tests/test_llm_correction_validator.py `
      tests/test_llm_text_corrector.py tests/test_llm_api.py tests/test_llm_standalone.py
    if ($LASTEXITCODE -ne 0) { throw "Testes falharam: compilação interrompida." }
  }

  Step "PyInstaller"
  & $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath $Dist --workpath $Work $Spec
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Exe)) { throw "PyInstaller não gerou $Exe." }

  Step "Verificação: nenhuma chave embutida"
  $bytes = [System.IO.File]::ReadAllBytes($Exe)
  $latin = [System.Text.Encoding]::GetEncoding(28591).GetString($bytes)
  if ($latin -match "gsk_[A-Za-z0-9]{20,}") { throw "O executável contém algo com formato de chave Groq (gsk_...)." }
  $key = $env:GROQ_API_KEY
  if (-not $key) { $key = [Environment]::GetEnvironmentVariable("GROQ_API_KEY", "User") }
  if ($key -and $latin.Contains($key)) { throw "O executável contém o valor de GROQ_API_KEY." }
  Remove-Variable key, latin, bytes
  Write-Host "Nenhuma chave encontrada no executável."

  Step "Autoteste do executável"
  $selftest = Join-Path $Work "selftest.json"
  if (Test-Path $selftest) { Remove-Item $selftest }
  $proc = Start-Process -FilePath $Exe -ArgumentList "--selftest", "--selftest-out", "`"$selftest`"" -Wait -PassThru
  $report = Get-Content $selftest -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($proc.ExitCode -ne 0 -or -not $report.ok) { throw "Autoteste do executável falhou (código $($proc.ExitCode)). Veja $selftest." }
  $report.checks.PSObject.Properties | ForEach-Object { Write-Host ("  {0}: {1}" -f $_.Name, $_.Value.detail) }

  $hash = (Get-FileHash $Exe -Algorithm SHA256).Hash
  $info = [ordered]@{
    exe = $Exe; sha256 = $hash; size_bytes = (Get-Item $Exe).Length; built_at = (Get-Date).ToString("o")
    python = $version; pyinstaller = (& $Py -m PyInstaller --version); selftest = $report
  }
  $info | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $Dist "postprocessor-build.json") -Encoding UTF8
  Step "Pronto"
  Write-Host "$Exe"
  Write-Host ("SHA-256 {0} · {1:N1} MB" -f $hash, ((Get-Item $Exe).Length / 1MB))
} finally {
  Pop-Location
}
