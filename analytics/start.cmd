@echo off
setlocal
cd /d "%~dp0.."
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=2"
"notebooks\agro\Scripts\python.exe" -B -X utf8 -m analytics
if errorlevel 1 pause
