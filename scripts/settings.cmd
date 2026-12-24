@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONPATH=%CD%\src"
start "" ".dub\venv\Scripts\pythonw.exe" -X utf8 -m shengying --settings
