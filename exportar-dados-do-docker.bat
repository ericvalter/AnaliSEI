@echo off
rem Traz as analises e os PDFs do AnaliSEI do Docker para a versao sem Docker.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\exportar-dados-docker.ps1"
pause
