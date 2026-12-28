@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
call START.cmd live
exit /b %ERRORLEVEL%
