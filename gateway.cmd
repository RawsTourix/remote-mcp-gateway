@echo off
setlocal DisableDelayedExpansion
set "runtime=%~dp0.gateway-runtime"
if not exist "%runtime%\env\ready" goto missing
if not exist "%runtime%\env\Scripts\python.exe" goto missing
"%runtime%\env\Scripts\python.exe" -I "%~dp0tools\launch.py" %*
exit /b %errorlevel%
:missing
echo Run install.cmd first. 1>&2
exit /b 1
