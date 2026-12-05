@echo off
cd /d "%~dp0"
call .venv\Scripts\activate
set /p SYMBOL=Enter MT5 symbol (e.g. XAUUSD): 
python train_ai.py --symbol %SYMBOL% --horizons 60 180 300 --cost-bps 1.0
pause
