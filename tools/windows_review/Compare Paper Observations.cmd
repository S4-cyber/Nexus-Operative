@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "TCL_LIBRARY=%~dp0runtime-win\tcl\tcl8.6"
set "TK_LIBRARY=%~dp0runtime-win\tcl\tk8.6"
if /i "%~1"=="--check" goto check
"%~dp0runtime-win\python.exe" -I -B -u -X utf8 "%~dp0Nexus-Operative\tools\windows_review\observations.py"
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
:check
"%~dp0runtime-win\python.exe" -I -B -u -X utf8 "%~dp0Nexus-Operative\tools\windows_review\observations.py" --check
exit /b %errorlevel%
