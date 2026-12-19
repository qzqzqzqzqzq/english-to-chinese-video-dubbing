@echo off
cd /d "%~dp0"
start "" ".dub\venv\Scripts\pythonw.exe" -X utf8 studio.py %*
