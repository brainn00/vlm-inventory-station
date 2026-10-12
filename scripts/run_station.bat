@echo off
rem Start the station by hand (development and testing). Shows a console
rem window with the log, which helps when something goes wrong.
cd /d "%~dp0.."
python app.py %*
pause
