@echo off
cd /d "%~dp0"
rem pythonw runs the app with no window, so this one can close straight away
where pythonw >nul 2>nul && (start "" pythonw server.py & exit /b)
python server.py
if errorlevel 1 pause
