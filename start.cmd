@echo off
rem Double-click to set up and open VI Vehicle Mods (runs start.ps1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 pause
