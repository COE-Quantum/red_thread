@echo off
rem Double-click to start Red Thread (Ollama + backend + frontend). Options: see start.ps1,
rem for example:  start.cmd -NoLlm -FrontendPort 5174
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 pause
