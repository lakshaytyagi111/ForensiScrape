@echo off
rem Double-click to start ForensiScrape. The first time this also installs it.
title ForensiScrape
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0backend\start-local.ps1" -OpenBrowser %*
if errorlevel 1 pause
