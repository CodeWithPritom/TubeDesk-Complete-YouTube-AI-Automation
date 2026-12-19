@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM Daily launch: prefer windowless pythonw so no CMD stays open.
set "APP_PY="
set "APP_PYW="
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" -c "import sys" >nul 2>&1
  if not errorlevel 1 set "APP_PY=venv\Scripts\python.exe"
)
if exist "venv\Scripts\pythonw.exe" set "APP_PYW=venv\Scripts\pythonw.exe"

if not defined APP_PY (
  echo [ERROR] Virtual environment missing or broken.
  echo FIX: double-click SETUP.bat once, then run START.bat again.
  pause
  exit /b 1
)

"%APP_PY%" -c "import PyQt6" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] PyQt6 not installed in venv.
  echo FIX: double-click SETUP.bat then try again.
  pause
  exit /b 1
)

if defined APP_PYW (
  start "" "%APP_PYW%" "%~dp0main.py"
  exit /b 0
)

"%APP_PY%" main.py
set "ERR=%ERRORLEVEL%"
if not "%ERR%"=="0" (
  echo TubeDesk closed with an error  (code %ERR%)
  pause
  exit /b %ERR%
)
endlocal
