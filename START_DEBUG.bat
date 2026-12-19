@echo off
setlocal EnableExtensions
title TubeDesk (debug console)
cd /d "%~dp0"

echo.
echo ============================================================
echo   TubeDesk  -  debug launch (console stays open)
echo ============================================================
echo.

set "APP_PY="
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" -c "import sys" >nul 2>&1
  if not errorlevel 1 set "APP_PY=venv\Scripts\python.exe"
)

if not defined APP_PY (
  echo [ERROR] Virtual environment missing or broken.
  echo FIX: double-click SETUP.bat once, then run START_DEBUG.bat again.
  pause
  exit /b 1
)

echo [OK] Python ready
"%APP_PY%" --version
echo.

"%APP_PY%" -c "import PyQt6" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] PyQt6 not installed in venv.
  echo FIX: double-click SETUP.bat then try again.
  pause
  exit /b 1
)

echo [..] Opening desktop window with console logging...
echo.

"%APP_PY%" main.py
set "ERR=%ERRORLEVEL%"

echo.
if not "%ERR%"=="0" (
  echo ============================================================
  echo   TubeDesk closed with an error  (code %ERR%)
  echo ============================================================
  echo   Logs: logs\tubedesk.log
  echo ============================================================
  echo.
  pause
  exit /b %ERR%
)

endlocal
