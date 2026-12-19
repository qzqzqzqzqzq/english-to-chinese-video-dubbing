@echo off
setlocal
cd /d "%~dp0"
".dub\venv\Scripts\python.exe" -X utf8 -u progress.py online %*
if errorlevel 1 pause
