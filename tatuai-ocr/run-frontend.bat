@echo off
cd /d "%~dp0"
echo Servidor estatico: http://127.0.0.1:5500/web/static/index.html#nova
echo Backend precisa estar em http://127.0.0.1:8000 (run.bat)
python -m http.server 5500 --bind 127.0.0.1
