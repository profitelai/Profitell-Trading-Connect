@echo off
rem Double-click to start Profitell Trading Connector on Windows.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m profitell_connect
) else (
  python -m profitell_connect
)
pause
