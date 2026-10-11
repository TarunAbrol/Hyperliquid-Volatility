@echo off
cd /d "%~dp0"
pip install -q -r requirements.txt
start "" "dashboard\index.html"
python live.py
pause
