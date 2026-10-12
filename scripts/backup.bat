@echo off
rem Nightly backup. Task Scheduler runs this once a day.
rem Safe to run while the station is open: SQLite's backup API copies a
rem consistent snapshot.

setlocal
set PYTHON=python
cd /d "%~dp0.."
if not exist logs mkdir logs
%PYTHON% app.py --backup >> logs\backup.log 2>&1
endlocal
