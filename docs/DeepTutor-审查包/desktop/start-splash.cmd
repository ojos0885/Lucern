@echo off
rem Start the splash page server at login, so double-clicking the shortcut only
rem has to open a window (no waiting for a Python process to bind a port).
rem
rem The port comes from data\ports.env (pick-ports.py). Passed as an env var so
rem the server and the launcher agree even when 8099 was busy and we shifted.
setlocal
set "DTDIR=%~dp0.."
for %%I in ("%DTDIR%") do set "DTDIR=%%~fI"
set "PY=%DTDIR%\.venv\Scripts\pythonw.exe"
set "SPLASH_PORT=8099"
if exist "%DTDIR%\data\ports.env" (
  for /f "usebackq tokens=1,2 delims==" %%a in ("%DTDIR%\data\ports.env") do (
    if /i "%%a"=="SPLASH_PORT" set "SPLASH_PORT=%%b"
  )
)
if not exist "%DTDIR%\data" mkdir "%DTDIR%\data"
set "DEEPTUTOR_HOME=%DTDIR%"
set "SPLASH_PORT=%SPLASH_PORT%"
start "" /b "%PY%" "%~dp0splash-server.py"
exit /b 0
