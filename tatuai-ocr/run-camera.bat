@echo off
cd /d "%~dp0"
set PYTHONPATH=%~dp0
echo TATUAI OCR - camera local (ESPACO captura, A automatico, Q sai)
python -m camera.camera_ocr %*
