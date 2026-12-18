@echo off
rem Inicia o AnaliSEI sem Docker. Na primeira vez, prepara o que falta.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\iniciar.ps1"
if errorlevel 1 pause
