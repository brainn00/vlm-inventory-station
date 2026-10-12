@echo off
rem Keeps the station running. Task Scheduler starts this at logon.
rem
rem Exit codes from app.py:
rem   0  closed on purpose (Admin > System > Exit app): stop
rem   3  another copy is already running: stop
rem   anything else (crash): wait 5 seconds and start again
rem
rem PYTHON can be changed to a full path, for example
rem   set PYTHON="C:\Program Files\Python312\pythonw.exe"
rem pythonw runs without a console window.

setlocal
set PYTHON=pythonw
cd /d "%~dp0.."
if not exist logs mkdir logs

:loop
%PYTHON% app.py %*
set CODE=%ERRORLEVEL%
if "%CODE%"=="0" goto :end
if "%CODE%"=="3" goto :end
echo %DATE% %TIME% station exited with code %CODE%, restarting in 5 s>> logs\watchdog.log
timeout /t 5 /nobreak >nul
goto loop

:end
endlocal
