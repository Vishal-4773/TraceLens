@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call "%~dp0START.cmd" demo
exit /b %ERRORLEVEL%
