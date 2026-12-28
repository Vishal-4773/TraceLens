@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
title TraceLens - Desktop
if not exist "run.py" goto fail
if not exist "requirements.txt" goto fail
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "ERRORLEVEL="
set "CHECK=import sys, venv, ensurepip; sys.exit(0 if sys.version_info[:2] >= (3,10) and sys.maxsize > 2**32 else 1)"
set "VENV=.venv"
set "RUNTIME=.venv\Scripts\python.exe"
if not exist "%RUNTIME%" goto alternate
"%RUNTIME%" -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto dependencies

:alternate
if exist ".venv" set "VENV=.venv-tracelens"
if not exist ".venv-tracelens\Scripts\python.exe" goto detect
set "VENV=.venv-tracelens"
set "RUNTIME=.venv-tracelens\Scripts\python.exe"
"%RUNTIME%" -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto dependencies

:detect
echo TraceLens - finding a compatible installed 64-bit Python...
set "RUNTIME=%VENV%\Scripts\python.exe"
set "BASE=py"
py -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto create
set "BASE=python"
python -I -c "%CHECK%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto create
goto nopy

:create
if /i "%~1"=="check" goto needsetup
echo Creating the project environment in %VENV% ...
%BASE% -I -m venv "%VENV%"
if not "%ERRORLEVEL%"=="0" goto fail
if not exist "%RUNTIME%" goto fail

:dependencies
rem Check for packages without loading Qt and scikit-learn twice on each launch.
set "IMPORTS=import PySide6.QtWidgets, psutil, numpy, sklearn, win32evtlog, threadpoolctl"
if /i "%~1"=="check" goto fullcheck
if /i "%~1"=="setup" goto fullcheck
"%RUNTIME%" -I -c "import sys, importlib.util as u; sys.exit(0 if all(u.find_spec(m) is not None for m in ('PySide6','psutil','numpy','sklearn','win32evtlog','threadpoolctl')) else 1)"
if "%ERRORLEVEL%"=="0" goto open
:fullcheck
"%RUNTIME%" -I -c "%IMPORTS%" >nul 2>&1
if "%ERRORLEVEL%"=="0" goto open
if /i "%~1"=="check" goto needsetup
echo.
echo TraceLens needs Python packages listed in requirements.txt.
echo Packages will be downloaded from PyPI into %VENV% only.
echo No administrator access or security setting changes are required.
if /i "%~1"=="setup" goto install
choice /C YN /N /M "Install dependencies now? [Y/N] "
if not "%ERRORLEVEL%"=="1" goto declined

:install
"%RUNTIME%" -I -m pip --isolated install --index-url https://pypi.org/simple --disable-pip-version-check --only-binary=:all: -r requirements.txt
if not "%ERRORLEVEL%"=="0" goto fail
"%RUNTIME%" -I -c "%IMPORTS%"
if not "%ERRORLEVEL%"=="0" goto fail

:open
if /i "%~1"=="check" exit /b 0
if /i "%~1"=="setup" exit /b 0
if /i "%~1"=="demo" goto demo
if /i "%~1"=="live" goto live
"%RUNTIME%" run.py
if not "%ERRORLEVEL%"=="0" goto fail
exit /b 0

:live
"%RUNTIME%" -I live_dashboard.py
if not "%ERRORLEVEL%"=="0" goto fail
exit /b 0

:demo
"%RUNTIME%" run.py --interview
if not "%ERRORLEVEL%"=="0" goto fail
exit /b 0

:needsetup
echo Dependencies or compatible environment missing. Run START.cmd setup first.
exit /b 1

:declined
echo Installation cancelled. TraceLens has not started.
exit /b 0

:nopy
echo No compatible default Python was found. Use a full 64-bit Python 3.10 or newer.
echo With the Windows Python install manager, run py install 3.12 in PowerShell.
echo Then open START.cmd again. Python is also available at https://www.python.org/downloads/
if /i "%~1"=="check" exit /b 1
if /i "%~1"=="setup" exit /b 1
pause
exit /b 1

:fail
echo Setup or launch failed. Check the message above and your internet connection.
echo Extract the full ZIP to a writable folder before opening START.cmd.
if /i "%~1"=="check" exit /b 1
if /i "%~1"=="setup" exit /b 1
pause
exit /b 1
