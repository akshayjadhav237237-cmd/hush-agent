@echo off
rem One-click start for Hush on Windows: installs what is missing, then opens the dashboard.
rem Optional flags: --venv, --api-only, --reinstall, --no-open, --help
setlocal
cd /d "%~dp0"

set "USE_VENV=0"
set "API_ONLY=0"
set "REINSTALL=0"
set "NO_OPEN=0"

:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="--venv" (
  set "USE_VENV=1"
  shift
  goto parse_args
)
if /i "%~1"=="--api-only" (
  set "API_ONLY=1"
  shift
  goto parse_args
)
if /i "%~1"=="--reinstall" (
  set "REINSTALL=1"
  shift
  goto parse_args
)
if /i "%~1"=="--no-open" (
  set "NO_OPEN=1"
  shift
  goto parse_args
)
if /i "%~1"=="--help" goto show_help
if /i "%~1"=="-h" goto show_help
echo Unknown option: %~1
echo Run "Start-Hush.bat --help" for usage.
exit /b 2

:show_help
echo Usage: Start-Hush.bat [options]
echo.
echo Options:
echo   --venv        Create and use a .venv folder in this directory.
echo   --api-only    Install agent\requirements-api.txt (no browser or desktop packages).
echo   --reinstall   Re-run pip install even if the dependency marker matches.
echo   --no-open     Install and build without starting the server.
echo   -h, --help    Show this help message.
exit /b 0

:args_done
if not exist agent (
  echo The agent folder is missing. Re-download or unpack Hush again.
  pause
  exit /b 1
)

rem If a local .venv already exists, use it automatically.
if exist ".venv\Scripts\python.exe" set "USE_VENV=1"

set "PY_CMD="
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 (
  set "PY_CMD=python"
) else (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PY_CMD=py -3"
  )
)

if not defined PY_CMD (
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  echo Then double-click Start-Hush.bat again.
  pause
  exit /b 1
)

if "%USE_VENV%"=="1" (
  if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
      echo.
      echo Creating the virtual environment failed. Check the message above and try again.
      pause
      exit /b 1
    )
  )
  set "PY_RUN=%~dp0.venv\Scripts\python.exe"
  set "DEPS_MARKER=.venv\.deps-installed"
) else (
  set "PY_RUN=%PY_CMD%"
  set "DEPS_MARKER=agent\.deps-installed"
)

if "%API_ONLY%"=="1" (
  set "REQ_FILE=agent\requirements-api.txt"
  set "PROFILE=api"
) else (
  set "REQ_FILE=agent\requirements.txt"
  set "PROFILE=full"
)

if not exist "%REQ_FILE%" (
  echo Requirements file not found: %REQ_FILE%
  pause
  exit /b 1
)

set "NEEDS_PIP=1"
if "%REINSTALL%"=="1" goto install_deps
if not exist "%DEPS_MARKER%" goto install_deps
set "INSTALLED_PROFILE="
set /p INSTALLED_PROFILE=<"%DEPS_MARKER%"
if /i "%INSTALLED_PROFILE%"=="%PROFILE%" set "NEEDS_PIP=0"
rem Compatibility with existing marker files that contain "done".
if /i "%INSTALLED_PROFILE%"=="done" if "%PROFILE%"=="full" set "NEEDS_PIP=0"

:install_deps

if "%NEEDS_PIP%"=="1" (
  echo Installing Python packages from %REQ_FILE%. This can take a few minutes...
  if "%USE_VENV%"=="1" (
    "%PY_RUN%" -m pip install -r "%REQ_FILE%"
  ) else (
    %PY_RUN% -m pip install -r "%REQ_FILE%"
  )
  if errorlevel 1 (
    echo.
    echo Installing Python packages failed. Read the message above, fix it, then run this file again.
    pause
    exit /b 1
  )
  >"%DEPS_MARKER%" echo %PROFILE%
)

if not exist dist\app.html (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo Node.js was not found, so the dashboard cannot be built.
    echo Install Node.js 22+ from https://nodejs.org and run this file again.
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

if "%NO_OPEN%"=="1" (
  echo Hush is ready. Run Start-Hush.bat without --no-open to start the dashboard.
  exit /b 0
)

cd agent
if errorlevel 1 (
  echo The agent folder is missing. Re-download or unpack Hush again.
  pause
  exit /b 1
)

echo Starting Hush. Your browser will open. Close this window to stop Hush.
if "%USE_VENV%"=="1" (
  "%PY_RUN%" -m server.app --open
) else (
  %PY_RUN% -m server.app --open
)
set "SERVER_EXIT=%ERRORLEVEL%"
if not "%SERVER_EXIT%"=="0" (
  echo.
  echo Hush stopped with exit code %SERVER_EXIT%. Read the message above for details.
)
pause
exit /b %SERVER_EXIT%
