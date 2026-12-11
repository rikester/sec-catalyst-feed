@echo off
setlocal
cd /d "%~dp0"

echo Checking Alpaca PAPER Trading Account ^& Positions...
echo.
".venv\Scripts\sec-catalyst-bot.exe" paper-status

echo.
pause
