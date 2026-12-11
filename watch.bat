@echo off
setlocal
cd /d "%~dp0"
echo Starting SEC EDGAR Catalyst Bot (continuous watch, every 120 seconds)...
echo Press Ctrl+C at any time to stop.
uv run sec-catalyst-bot watch --interval 120 %*
echo.
pause
