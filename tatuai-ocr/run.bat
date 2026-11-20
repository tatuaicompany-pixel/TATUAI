@echo off
set PYTHONPATH=%~dp0
cd /d %~dp0
echo TATUAI OCR - backend em http://127.0.0.1:8000
echo Frontend: run-frontend.bat  ->  http://127.0.0.1:5500/web/static/index.html#nova
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000 --reload
