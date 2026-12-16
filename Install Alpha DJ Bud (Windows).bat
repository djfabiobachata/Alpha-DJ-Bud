@echo off
rem Alpha DJ Bud installer for Windows: double-click this file.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\windows\install.ps1"
if errorlevel 1 pause
