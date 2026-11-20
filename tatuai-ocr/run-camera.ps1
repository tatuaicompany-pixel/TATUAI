$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$env:PYTHONPATH = $root
Write-Host "TATUAI OCR - camera local (ESPACO captura, A automatico, Q sai)"
python -m camera.camera_ocr @args
