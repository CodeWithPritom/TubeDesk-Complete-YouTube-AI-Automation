@echo off
setlocal EnableExtensions
title TubeDesk - First Time Setup
cd /d "%~dp0"

echo.
echo ============================================================
echo   TubeDesk Setup  -  one-time install
echo ============================================================
echo.
echo   This will:
echo     1. Find a working Python on your PC
echo     2. Create / repair the virtual environment
echo     3. Install required packages
echo     4. Create a Desktop shortcut
echo.
echo   Keep this window open until it finishes.
echo ============================================================
echo.

REM Prefer py launcher, then python on PATH
set "PYEXE="
where py >nul 2>&1 && (
  py -3 -c "import sys; print(sys.executable)" > "%TEMP%\tubedesk_py.txt" 2>nul
  if exist "%TEMP%\tubedesk_py.txt" (
    set /p PYEXE=<"%TEMP%\tubedesk_py.txt"
  )
)

if not defined PYEXE (
  where python >nul 2>&1 && (
    for /f "delims=" %%i in ('where python') do (
      if not defined PYEXE set "PYEXE=%%i"
    )
  )
)

if not defined PYEXE (
  echo [ERROR] Python not found.
  echo.
  echo Install Python 3.11 or 3.12 from https://www.python.org/downloads/
  echo IMPORTANT: check "Add python.exe to PATH" during install.
  echo Then run SETUP.bat again.
  echo.
  pause
  exit /b 1
)

echo [OK] Using Python:
"%PYEXE%" --version
echo     %PYEXE%
echo.

REM Detect broken venv (missing python.exe or broken home path)
set "NEED_VENV=0"
if not exist "venv\Scripts\python.exe" set "NEED_VENV=1"
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" -c "import sys" >nul 2>&1
  if errorlevel 1 set "NEED_VENV=1"
)

if "%NEED_VENV%"=="1" (
  echo [..] Creating virtual environment...
  if exist "venv" (
    echo [..] Old / broken venv found - removing...
    rmdir /s /q "venv" 2>nul
  )
  "%PYEXE%" -m venv venv
  if errorlevel 1 (
    echo [ERROR] Could not create venv.
    pause
    exit /b 1
  )
  echo [OK] venv created.
) else (
  echo [OK] Existing venv looks healthy.
)

echo.
echo [..] Upgrading pip...
"venv\Scripts\python.exe" -m pip install --upgrade pip
echo.
echo [..] Installing requirements (this can take several minutes)...
"venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [WARN] Some packages failed. Trying again without GPU CUDA wheels...
  "venv\Scripts\python.exe" -m pip install PyQt6 psutil faster-whisper groq pydantic python-dotenv tqdm google-api-python-client google-auth-oauthlib google-auth-httplib2 playwright imageio-ffmpeg moviepy Pillow fastapi uvicorn httpx jinja2
)

echo.
echo [..] Creating Desktop shortcut...
"venv\Scripts\python.exe" create_desktop_shortcut.py

echo.
echo ============================================================
echo   SETUP COMPLETE
echo ============================================================
echo   Next step: double-click the Desktop shortcut "TubeDesk"
echo   or START.bat  (debug console: START_DEBUG.bat).
echo ============================================================
echo.
pause
endlocal
