@echo off
rem Atalho: duplo clique ou "packaging\build.bat" (repassa os mesmos parametros do build.ps1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
pause
