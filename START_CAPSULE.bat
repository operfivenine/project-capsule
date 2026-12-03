@echo off
cd /d "%~dp0"
python tools\capsule_gui.py
if errorlevel 1 pause
