@echo off
setlocal
cd /d "%~dp0"
if not defined AGRO_HOME set "AGRO_HOME=%CD%"
set "AGRO_RESEARCH_ROOT=%AGRO_HOME%\data\ml_research\astra_experiments"
if not exist "%AGRO_HOME%\notebooks\agro\Scripts\python.exe" goto missing
if not exist "%AGRO_RESEARCH_ROOT%\v5\models\contract.json" goto missing
if /I "%~1"=="check" goto check
"%AGRO_HOME%\notebooks\agro\Scripts\python.exe" -B -X utf8 -m backend.test_gui --demo
if errorlevel 1 pause
exit /b
:check
"%AGRO_HOME%\notebooks\agro\Scripts\python.exe" -B -X utf8 -m backend.test_gui
if errorlevel 1 exit /b 1
"%AGRO_HOME%\notebooks\agro\Scripts\python.exe" -B -X utf8 -m backend.test_gui --rehearse
exit /b %errorlevel%
:missing
echo Set AGRO_HOME to the trusted AgroHelper installation. See README.md.
pause
exit /b 1
