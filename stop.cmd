@echo off
rem Double-click to stop ForensiScrape, also after its window was closed.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0backend\start-local.ps1" -Stop %*
pause
