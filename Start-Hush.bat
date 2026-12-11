@echo off
rem One-click start for Hush on Windows: installs what is missing, then opens the dashboard.
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install Python 3.10 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup. Then double-click this file again.
  pause
  exit /b 1
)

if not exist agent\.deps-installed (
  echo Installing Python packages. This happens once and can take a few minutes...
  python -m pip install -r agent\requirements.txt
  if errorlevel 1 (
    echo.
    echo Installing the packages failed. Read the message above, fix it, then run this file again.
    pause
    exit /b 1
  )
  echo done> agent\.deps-installed
)

if not exist dist\app.html (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo Node.js was not found, so the dashboard cannot be built. Install it from https://nodejs.org and run this file again.
    pause
    exit /b 1
  )
  echo Building the dashboard. This happens once...
  call npm install
  call npm run build
)

cd agent
echo Starting Hush. Your browser will open. Close this window to stop Hush.
python -m server.app --open
pause
