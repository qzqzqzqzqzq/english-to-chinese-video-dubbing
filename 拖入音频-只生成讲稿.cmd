@echo off
setlocal
cd /d "%~dp0"
".dub\venv\Scripts\python.exe" -X utf8 -u progress.py draft %*
if errorlevel 1 pause
