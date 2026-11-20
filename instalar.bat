@echo off
rem Instala o TATUAI neste Windows (Python, Node.js, executavel, EduTrack e legendas).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
echo.
pause
