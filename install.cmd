@echo off
setlocal DisableDelayedExpansion
set "version="
set PYLAUNCHER_ALLOW_INSTALL=
set PYLAUNCHER_ALWAYS_INSTALL=
set PYTHON_MANAGER_AUTOMATIC_INSTALL=false
for %%I in (python.exe) do set "exe=%%~$PATH:I"
if not defined exe goto launcher
"%exe%" -I "%~dp0tools\install.py" --probe >nul 2>nul
if not errorlevel 1 goto selected
:launcher
for %%I in (py.exe) do set "exe=%%~$PATH:I"
if not defined exe goto missing
set "version=-3.13"
"%exe%" %version% -I "%~dp0tools\install.py" --probe >nul 2>nul
if not errorlevel 1 goto selected
set "version=-3.12"
"%exe%" %version% -I "%~dp0tools\install.py" --probe >nul 2>nul
if errorlevel 1 goto missing
:selected
"%exe%" %version% -I "%~dp0tools\install.py" %*
exit /b %errorlevel%
:missing
echo Install standard CPython 3.13 or 3.12 x64 with the Python launcher or add it to PATH. 1>&2
exit /b 1
