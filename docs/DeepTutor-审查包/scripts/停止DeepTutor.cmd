@echo off
chcp 65001 >nul
setlocal
set "HOME_DIR=%~dp0"
set "PATH=%HOME_DIR%node;%PATH%"
cd /d "%HOME_DIR%"
"%HOME_DIR%.venv\Scripts\deeptutor.exe" stop --home "%HOME_DIR%"
if exist "%HOME_DIR%local-embed\stop-embed.cmd" call "%HOME_DIR%local-embed\stop-embed.cmd"
echo.
echo 已尝试停止 DeepTutor。
pause
