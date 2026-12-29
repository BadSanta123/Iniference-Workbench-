@echo off
setlocal
cd /d "%~dp0"
if not exist "requirements.txt" (
  echo Extract the complete ZIP to a normal folder before starting Workbench.
  pause
  exit /b 1
)
where py >nul 2>&1
if errorlevel 1 (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/windows/
    echo Select Add Python to PATH during installation.
    pause
    exit /b 1
  )
  set "PY=python"
) else (
  set "PY=py -3"
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating local Python environment...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
if not exist ".venv\installed.ok" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
  echo ready>".venv\installed.ok"
)
".venv\Scripts\python.exe" workbench.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo Workbench could not start. See the error above.
pause
exit /b 1
