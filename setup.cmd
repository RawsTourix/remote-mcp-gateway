@echo off
setlocal DisableDelayedExpansion
call "%~dp0install.cmd"
if errorlevel 1 exit /b %errorlevel%
"%~dp0gateway.cmd" deploy setup %*
