<#
    TATU'AI LENS NEXT - executa o Python oficial (3.12.10 do venv oficial) com verificacao previa.

    Uso (qualquer operacao Python do projeto: testes, scripts, manutencao, pip):
      .\tools\lens-python.ps1 -m pytest -q
      .\tools\lens-python.ps1 -m lens_next check
      .\tools\lens-python.ps1 -m pip install -r requirements.lock.txt

    Antes de repassar os argumentos, confere sys.executable, sys.version, sys.prefix, sys.base_prefix e o
    site-packages efetivo. Qualquer divergencia interrompe a execucao (codigo 3). Regra:
    docs\engineering\python-runtime.md
#>
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $env:USERPROFILE '.tatuai\lens-next\venv'
$Py = Join-Path $VenvDir 'Scripts\python.exe'
$OfficialVersion = '3.12.10'

if (-not (Test-Path -LiteralPath $Py)) {
    Write-Error "Runtime oficial nao encontrado: $Py (veja docs\engineering\python-runtime.md)"
    exit 3
}
# Sem aspas duplas: o PowerShell 5.1 as remove ao repassar argumentos a executaveis nativos.
$probe = "import json, sys, sysconfig; print(json.dumps({'executable': sys.executable, 'version': sys.version.split()[0], 'prefix': sys.prefix, 'base_prefix': sys.base_prefix, 'purelib': sysconfig.get_paths()['purelib']}))"
$info = (& $Py -X utf8 -I -c $probe | Out-String) | ConvertFrom-Json
$venvFull = [System.IO.Path]::GetFullPath($VenvDir).TrimEnd('\')
$problems = @()
if ($info.version -ne $OfficialVersion) { $problems += "versao $($info.version) (exigida $OfficialVersion)" }
if ($info.prefix -eq $info.base_prefix) { $problems += 'fora de ambiente virtual' }
elseif (-not [string]::Equals(([string]$info.prefix).TrimEnd('\'), $venvFull, [System.StringComparison]::OrdinalIgnoreCase)) { $problems += "venv nao oficial: $($info.prefix)" }
if (-not ([string]$info.purelib).StartsWith($venvFull, [System.StringComparison]::OrdinalIgnoreCase)) { $problems += "site-packages fora do venv: $($info.purelib)" }
if ($problems.Count -gt 0) {
    Write-Error ("Runtime Python incorreto: " + ($problems -join '; '))
    exit 3
}
Write-Host ("[lens-python] {0} | Python {1} | prefix {2} | base {3}" -f $info.executable, $info.version, $info.prefix, $info.base_prefix)

$env:PYTHONPATH = Join-Path $ProjectRoot 'src'
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
Push-Location -LiteralPath $ProjectRoot
try {
    & $Py -X utf8 @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
