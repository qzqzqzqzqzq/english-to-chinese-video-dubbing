@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONPATH=%CD%\src"
".dub\venv\Scripts\python.exe" -X utf8 -u -m shengying --audio-ui draft %*
if errorlevel 1 pause
