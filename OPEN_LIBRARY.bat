@echo off
cd /d "%~dp0"
python tools\library_window.py --project "%~dp0."
if errorlevel 1 pause
