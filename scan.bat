@echo off
setlocal
cd /d "%~dp0"
echo Running SEC EDGAR Catalyst Bot (one-shot scan)...
uv run sec-catalyst-bot scan %*
echo.
pause
