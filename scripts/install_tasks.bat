@echo off
rem Create the two scheduled tasks. Run once, as an administrator, on the
rem station PC, signed in as the station account. IT may prefer to do this.
rem
rem   VLM Station          starts the station (with auto-restart) at logon
rem   VLM Station Backup   copies the database every night at 2:00 AM

setlocal
set HERE=%~dp0
schtasks /Create /F /TN "VLM Station" /TR "\"%HERE%station_loop.bat\"" /SC ONLOGON /RU "%USERDOMAIN%\%USERNAME%" /IT
schtasks /Create /F /TN "VLM Station Backup" /TR "\"%HERE%backup.bat\"" /SC DAILY /ST 02:00 /RU "%USERDOMAIN%\%USERNAME%" /IT
echo.
echo Done. Check them in Task Scheduler (taskschd.msc).
pause
endlocal
