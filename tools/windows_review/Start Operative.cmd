@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist "%~dp0runtime-win\python.exe" (
  echo Extract the entire Nexus ZIP first. Keep both projects together.
  pause
  exit /b 1
)
set "NEXUS_PORTABLE_DATA=%~dp0Review data\Operative"
set "NEXUS_BROWSER_MODE=1"
set "NEXUS_HEADLESS_MODE="
set "NEXUS_AUDIT_PATH="
set "NEXUS_RESERVE_PATH="
set "NEXUS_STRATEGY_MEMORY_PATH="
set "NEXUS_PORT=8000"
if /i "%~1"=="--check" goto check
echo Opening the paper portal in your browser. Leave this window open during review.
echo Press Ctrl+C here when finished.
"%~dp0runtime-win\python.exe" -E -s -B -u -X utf8 "%~dp0Nexus-Operative\portable\desktop.py"
if errorlevel 1 (
  echo Nexus closed with an error. Check START-HERE.md for platform requirements.
  pause
  exit /b 1
)
exit /b 0
:check
"%~dp0runtime-win\python.exe" -E -s -B -u -X utf8 "%~dp0Nexus-Operative\tools\windows_review\probe.py"
exit /b %errorlevel%
