@echo off
rem Started by the installer: install.cmd PLACE [options]
setlocal
set "HERE=%~dp0"
set "RAVEN_PLACE=%~1"
shift
set "OPTIONS="
:more
if "%~1"=="" goto go
set "OPTIONS=%OPTIONS% "%~1""
shift
goto more
:go
set "UV_PYTHON_INSTALL_DIR=%RAVEN_PLACE%\python"
set "UV_CACHE_DIR=%RAVEN_PLACE%\cache"
title Installing Proofcrow
"%HERE%uv.exe" run --quiet --no-config --no-project --managed-python --python 3.13 "%HERE%app\installed.py" install --uv "%HERE%uv.exe" %OPTIONS%
if not errorlevel 1 exit /b 0
if not defined RAVEN_SILENT pause
exit /b 1
