@echo off
setlocal
cd /d "%~dp0"
title DataPilot
set "PY=.venv\Scripts\python.exe"
set "READY=.venv\datapilot-2.0.ready"

rem ---- 1. A usable .venv (rebuilt if copied from another PC) ---------------
rem A copied .venv points at the original machine's Python in pyvenv.cfg, so it
rem cannot run here. Detect that and rebuild instead of failing with a confusing
rem error. This happens when the folder is zipped without excluding .venv.
if exist "%PY%" (
  "%PY%" -c "import sys" >nul 2>&1
  if errorlevel 1 (
    echo The bundled .venv belongs to another computer and cannot run here.
    echo Rebuilding it for this machine. This happens once.
    rmdir /s /q .venv >nul 2>&1
    if exist ".venv" goto environment_locked
  )
)

if not exist "%PY%" (
  set "HAVE_PY="
  py -3.12 -c "import sys" >nul 2>&1 && set "HAVE_PY=1"
  if not defined HAVE_PY (
    python -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1 && set "HAVE_PY=1"
  )
  if not defined HAVE_PY goto python_missing
  echo Creating the Python 3.12 environment...
  py -3.12 -m venv .venv >nul 2>&1
  if errorlevel 1 python -m venv .venv
  if not exist "%PY%" goto environment_failed
)

rem ---- 2. Install only when the requirements fingerprint changed -----------
rem Python writes the fingerprint to a temp file: certutil output is localized
rem and a quoted path inside for /f is not portable.
set "STAMP_FILE=%TEMP%\datapilot-stamp-%RANDOM%.txt"
"%PY%" -c "import hashlib,pathlib;pathlib.Path(r'%STAMP_FILE%').write_text(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())" 2>nul
set "STAMP="
if exist "%STAMP_FILE%" set /p STAMP=<"%STAMP_FILE%"
if exist "%STAMP_FILE%" del "%STAMP_FILE%" >nul 2>&1
if not defined STAMP goto install

if not exist "%READY%" goto install
set "INSTALLED="
set /p INSTALLED=<"%READY%"
if not "%INSTALLED%"=="%STAMP%" goto install
goto run

:install
echo Installing dependencies. Keep this window open; this happens only once.
rem The bundled wheels/ folder makes this work without internet. It holds only
rem what this project needs (about 160 MB); MS-Agent's optional torch,
rem transformers, scipy and media packages are deliberately not installed.
if exist "wheels\*.whl" (
  echo   - installing from the bundled wheels folder, no internet needed...
  rem MS-Agent itself is installed with --no-deps: its metadata names torch and
  rem friends, which are intentionally not bundled. requirements.txt then points
  rem pip at the wheels folder, so its own dependency resolution stays offline.
  rem --no-compile skips bytecode caches, the slowest part on a synced disk.
  "%PY%" -m pip --disable-pip-version-check install --no-index --find-links wheels --no-deps --no-warn-conflicts --no-compile "ms-agent==1.6.0"
  if errorlevel 1 goto bundled_install_failed
  "%PY%" -m pip --disable-pip-version-check install --no-index --find-links wheels --no-warn-conflicts --no-compile -r requirements.txt
  if errorlevel 1 goto bundled_install_failed
  goto installed
)

echo   - no wheels folder found, installing from the internet...
echo   - installing MS-Agent without optional extras...
"%PY%" -m pip --disable-pip-version-check install --no-deps --no-warn-conflicts --no-compile "ms-agent==1.6.0"
if errorlevel 1 goto install_failed
echo   - installing runtime dependencies...
"%PY%" -m pip --disable-pip-version-check install --no-warn-conflicts --no-compile -r requirements.txt
if errorlevel 1 goto install_failed

:installed
>"%READY%" echo %STAMP%

:run
echo Starting DataPilot. If the browser stays closed, open the URL printed below.
echo Keep this window open while using DataPilot. Press Ctrl+C to stop.
"%PY%" -m streamlit run app.py --server.headless false
if errorlevel 1 goto server_failed
exit /b 0

:python_missing
echo.
echo Python 3.12 was not found on this computer.
echo Install it from https://www.python.org/downloads/release/python-3129/
echo Tick "Add python.exe to PATH" during setup, then run this file again.
goto failed
:environment_failed
echo Could not create the Python environment. Reinstall Python 3.12 and try again.
goto failed
:environment_locked
echo.
echo Could not rebuild .venv: files are in use or read-only.
echo Close other DataPilot or Streamlit windows, then run this file again.
goto failed
:bundled_install_failed
echo.
echo Installing from the bundled wheels folder failed.
echo It may have been copied from a different Python version or an incomplete copy.
echo Retrying over the internet...
"%PY%" -m pip --disable-pip-version-check install --no-deps --no-warn-conflicts --no-compile "ms-agent==1.6.0"
if errorlevel 1 goto install_failed
"%PY%" -m pip --disable-pip-version-check install --no-warn-conflicts --no-compile -r requirements.txt
if errorlevel 1 goto install_failed
goto installed
:install_failed
echo Dependency installation failed. Check the network connection and try again.
goto failed
:server_failed
echo DataPilot could not start. Read the error above and check the README.
:failed
pause
exit /b 1
