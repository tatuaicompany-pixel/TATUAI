$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$env:PYTHONPATH = $root
Write-Host "TATUAI OCR — backend em http://127.0.0.1:8000"
Write-Host "Frontend recomendado: .\run-frontend.ps1 -> http://127.0.0.1:5500/web/static/index.html#nova"
Write-Host "Nao abra o HTML via file://. Use HTTP."
Write-Host "--reload ativo: editar web/api.py ou ocr_engine/ reinicia o servidor sozinho."
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000 --reload
