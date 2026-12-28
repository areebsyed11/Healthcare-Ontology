@echo off
cd /d "%~dp0"
if not exist healthcare.owl python builder.py
rem Open the browser a few seconds later, once the server is up.
start "" /min cmd /c "ping -n 5 127.0.0.1 >nul & start http://127.0.0.1:5000"
python webapp.py
if errorlevel 1 pause
