@echo off
rem One-click start for Hush on Windows: installs what is missing, then opens the dashboard.
setlocal
cd /d "%~dp0"

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/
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
  if errorlevel 1 (
    echo.
    echo Installing Node packages failed. Read the message above, fix it, then run this file again.
    pause
    exit /b 1
  )
  call npm run build
  if errorlevel 1 (
    echo.
    echo Building the dashboard failed. Read the message above, fix it, then run this file again.
    pause
    exit /b 1
  )
)

cd agent
if errorlevel 1 (
  echo The agent folder is missing. Re-download or unpack Hush again.
  pause
  exit /b 1
)
echo Starting Hush. Your browser will open. Close this window to stop Hush.
python -m server.app --open
pause
