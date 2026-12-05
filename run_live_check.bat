@echo off
cd /d "%~dp0"
call .venv\Scripts\activate
python live_check.py --seconds 15
pause
