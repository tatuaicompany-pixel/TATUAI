$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "Servidor estatico na raiz do projeto: http://127.0.0.1:5500"
Write-Host "Abra: http://127.0.0.1:5500/web/static/index.html#nova"
Write-Host "O backend precisa estar rodando em http://127.0.0.1:8000 (.\run.ps1)."
python -m http.server 5500 --bind 127.0.0.1
