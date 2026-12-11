@echo off
rem Fast path: start backend (uvicorn) and frontend (node) in parallel, skipping
rem the Python CLI wrapper (~7 s of interpreter + import overhead per start).
rem
rem Ports come from data\ports.env (written by desktop\pick-ports.py) so that a
rem busy 8001/3782 no longer means "the client will not start": the picker walks
rem forward to a free port and both services plus the splash page follow it.
setlocal
set "HOME_DIR=%~dp0..\"
for %%I in ("%HOME_DIR%") do set "HOME_DIR=%%~fI\"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not defined DEEPTUTOR_DESKTOP_LAZY_ROUTERS set "DEEPTUTOR_DESKTOP_LAZY_ROUTERS=1"
set "DEEPTUTOR_HOME=%HOME_DIR%"
set "PATH=%HOME_DIR%.venv\Scripts;%HOME_DIR%node;%PATH%"
set "DEEPTUTOR_MINERU_BACKEND=pipeline"
set "MINERU_MODEL_SOURCE=modelscope"
set "MODELSCOPE_CACHE=%HOME_DIR%.cache\modelscope"
set "HF_HOME=%HOME_DIR%.cache\huggingface"
set "MINERU_TOOLS_CONFIG_JSON=%HOME_DIR%.cache\mineru.json"
set "DEEPTUTOR_EMBED_CONCURRENCY=4"
set "HOSTNAME=0.0.0.0"

set "BACKEND_PORT=8001"
set "FRONTEND_PORT=3782"
set "BACKEND_STATE="
set "FRONTEND_STATE="
if exist "%HOME_DIR%data\ports.env" (
  for /f "usebackq tokens=1,2 delims==" %%a in ("%HOME_DIR%data\ports.env") do (
    if /i "%%a"=="BACKEND_PORT" set "BACKEND_PORT=%%b"
    if /i "%%a"=="FRONTEND_PORT" set "FRONTEND_PORT=%%b"
    if /i "%%a"=="BACKEND_STATE" set "BACKEND_STATE=%%b"
    if /i "%%a"=="FRONTEND_STATE" set "FRONTEND_STATE=%%b"
  )
)
set "PORT=%FRONTEND_PORT%"
if not defined DEEPTUTOR_API_BASE_URL set "DEEPTUTOR_API_BASE_URL=http://127.0.0.1:%BACKEND_PORT%"

set "WEB=%HOME_DIR%data\user\runtime\web"
if defined DEEPTUTOR_WEB_DIR set "WEB=%DEEPTUTOR_WEB_DIR%"
if not exist "%WEB%\server.js" (
  echo [fast-start] missing runtime web dir: %WEB% 1>&2
  exit /b 2
)

rem --- fast state check from data\ports.env (written by pick-ports.py); probe only if unset
set "START_BACKEND=1"
if /i "%BACKEND_STATE%"=="ours" (
  set "START_BACKEND=0"
) else if not defined BACKEND_STATE (
  call :listening %BACKEND_PORT%
  if not errorlevel 1 set "START_BACKEND=0"
)

set "START_FRONTEND=1"
if /i "%FRONTEND_STATE%"=="ours" (
  set "START_FRONTEND=0"
) else if not defined FRONTEND_STATE (
  call :listening %FRONTEND_PORT%
  if not errorlevel 1 set "START_FRONTEND=0"
)

rem --- backend + frontend launched immediately in parallel
if "%START_BACKEND%"=="1" (
  start "" /b "%HOME_DIR%.venv\Scripts\pythonw.exe" -m uvicorn deeptutor.api.main:app --host 0.0.0.0 --port %BACKEND_PORT% --log-level info --no-access-log --no-proxy-headers > "%HOME_DIR%data\backend.out.log" 2>&1
) else (
  echo [fast-start] backend already listening on %BACKEND_PORT% 1>&2
)

set "BACKEND_PORT=%BACKEND_PORT%"
if "%START_FRONTEND%"=="1" (
  start "" /b cmd /c ""%HOME_DIR%node\node.exe" "%WEB%\server.js" > "%HOME_DIR%data\frontend.out.log" 2>&1"
) else (
  echo [fast-start] frontend already listening on %FRONTEND_PORT% 1>&2
)

exit /b 0

:listening
rem 用 findstr 而不是 find：在 Git Bash / MSYS 环境里直接调 cmd 时，PATH 上的 `find`
rem 可能是 Unix 的 find，会报 "No such file or directory"。System32 里的 findstr 永远可靠。
netstat -ano -p tcp | "%SystemRoot%\System32\findstr.exe" /R /C:":%1 .*LISTENING" >nul
exit /b %errorlevel%
