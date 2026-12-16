@echo off
setlocal DisableDelayedExpansion
set "GATEWAY_BOOTSTRAP=1"
if exist "%~dp0.gateway-runtime\env\ready" goto install
choice /C YN /N /M "Install the locked Gateway runtime in this checkout? [Y/N] "
if errorlevel 2 exit /b 1
:install
call "%~dp0install.cmd"
if errorlevel 1 exit /b %errorlevel%
"%~dp0gateway.cmd" deploy setup %*
