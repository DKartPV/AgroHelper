@echo off
cd /d "%~dp0"
"notebooks\agro\Scripts\python.exe" -B -X utf8 -m backend
if errorlevel 1 pause
