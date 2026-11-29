@echo off
cd /d "%~dp0"
if not exist healthcare.owl python builder.py
start "" http://127.0.0.1:5000
python webapp.py
