@echo off

rem DeepTutor desktop launcher.

rem

rem Order matters: the window must appear *before* anything slow happens.

rem   1) start the tiny splash server (binds in ~0.15 s)

rem   2) open the app-mode window on the splash page (visible in ~1 s)

rem   3) start the backend in the background (hidden); the splash page polls

rem      /api/state and swaps itself to the real UI when warm-up is done

rem

rem Port checks use netstat (~100 ms) instead of powershell (~1 s per call):

rem three powershell probes alone used to cost ~3 s before the window appeared.

rem

rem Set DEEPTUTOR_USE_ELECTRON=1 to prefer the Electron shell instead.

setlocal enabledelayedexpansion

if /i not "%~1"=="hidden" (

    rem Hide the console frame immediately by re-launching through the VBS wrapper.

    start "" /b wscript.exe "%~dp0launch-desktop.vbs"

    exit /b 0

)

set "APPDIR=%~dp0"

set "DTDIR=%APPDIR%.."

set "LOG=%DTDIR%\data\launcher.log"

set "PY=%DTDIR%\.venv\Scripts\pythonw.exe"

set "SPLASH=http://127.0.0.1:8099/"

set "SPLASH_PORT=8099"

if not exist "%DTDIR%\data" mkdir "%DTDIR%\data"

echo [%TIME%] launcher start>> "%LOG%"

rem --- 0. ports -------------------------------------------------------------

rem A10: 8001/3782 may belong to something else. pick-ports.py walks forward to a

rem free port and writes data\ports.env, which fast-start.cmd and the splash

rem server both read. "ours" means an earlier DeepTutor is already there, and in

rem that case the port must NOT move (the running app is bound to it).

"%DTDIR%\.venv\Scripts\python.exe" "%APPDIR%pick-ports.py" >> "%LOG%" 2>&1

if exist "%DTDIR%\data\ports.env" (

    for /f "usebackq tokens=1,2 delims==" %%a in ("%DTDIR%\data\ports.env") do (

        if /i "%%a"=="SPLASH_PORT" set "SPLASH_PORT=%%b"

    )

)

set "SPLASH=http://127.0.0.1:!SPLASH_PORT!/"

rem --- 1. splash server -----------------------------------------------------

call :listening !SPLASH_PORT!

if errorlevel 1 (

    echo [%TIME%] starting splash server on !SPLASH_PORT!>> "%LOG%"

    set "SPLASH_PORT=!SPLASH_PORT!"

    start "" /b "%PY%" "%APPDIR%splash-server.py"

    rem Up to ~8 s: pythonw needs a moment to import and bind, and this loop must

    rem actually sleep (it used to spin 40 times in 80 ms and give up instantly).

    for /l %%i in (1,1,25) do (

        call :listening !SPLASH_PORT!

        if not errorlevel 1 goto :have_splash

        ping -n 2 127.0.0.1 >nul

    )

    echo [%TIME%] splash server did not bind>> "%LOG%"

)

:have_splash

rem --- 2. single instance -----------------------------------------------------

rem The Edge app window has no single-instance behaviour of its own: every

rem --app= launch creates another window (and another copy of the UI writing to

rem the same local backend). If a DeepTutor window already exists, focus it and

rem leave without starting anything.

rem

rem The result comes back through a file, not through %ERRORLEVEL%: if a

rem redirection ever fails the command does not run at all and errorlevel keeps

rem its previous value, which used to make this branch exit "silently".

set "FOCUS_OUT=%DTDIR%\data\focus-result.txt"

del "%FOCUS_OUT%" >nul 2>&1

powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%APPDIR%focus-app.ps1" > "%FOCUS_OUT%" 2>&1

set "FOCUS_RC=!errorlevel!"

if "!FOCUS_RC!"=="0" goto :already_open

rem --- 3. window first ------------------------------------------------------

if /i "%DEEPTUTOR_USE_ELECTRON%"=="1" if exist "%APPDIR%node_modules\electron\dist\electron.exe" (

    set "ELECTRON_RUN_AS_NODE="

    echo [%TIME%] launching electron>> "%LOG%"

    start "" /b "%APPDIR%node_modules\electron\dist\electron.exe" "%APPDIR%"

    goto :start_backend

)

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"

if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"

if not exist "%EDGE%" set "EDGE=%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"

if exist "%EDGE%" (

    echo [%TIME%] opening edge app window on splash>> "%LOG%"

    rem --disable-features=Translate: the "translate this page?" bubble kept

    rem covering the sidebar; the app is already in the user's language.

    start "" "%EDGE%" --app=%SPLASH% --window-size=1280,860 --disable-features=Translate,TranslateUI --lang=zh-CN --no-first-run

) else (

    echo [%TIME%] no edge, starting default browser>> "%LOG%"

    start "" %SPLASH%

)

:start_backend

rem --- 3. backend + frontend in the background, in parallel -------------------

rem fast-start.cmd skips the Python CLI wrapper (it re-imports the whole app

rem twice before spawning uvicorn) and starts the Next server at the same time,

rem instead of waiting for the backend to become ready first.

rem It is idempotent (it checks 8001 / 3782 itself), so we always hand off.

rem Note: no redirection into %LOG% here - fast-start.cmd runs for seconds and the

rem redirection would keep the log file open, making the *next* launch's own log

rem writes fail with "being used by another process". It writes its own logs.

echo [%TIME%] handing off to fast-start>> "%LOG%"

start "" /b cmd /c ""%APPDIR%fast-start.cmd""

echo [%TIME%] launcher done>> "%LOG%"

exit /b 0

:already_open

echo [%TIME%] existing window focused>> "%LOG%"

rem The window is there, but its backend may have died (stop script, crash,

rem reboot with the window restored). In that case still start the services -

rem just never open a second window.

call :listening 8001

if not errorlevel 1 (

    echo [%TIME%] backend alive, nothing else to do>> "%LOG%"

    exit /b 0

)

echo [%TIME%] backend down, restarting services for the open window>> "%LOG%"

start "" /b cmd /c ""%APPDIR%fast-start.cmd""

exit /b 0

rem --- helper: is anything LISTENING on %1? ---------------------------------

:listening

netstat -ano -p tcp 2>nul | "%SystemRoot%\System32\findstr.exe" /R /C:":%1 .*LISTENING" >nul

rem 用 findstr 而非 find：Git Bash/MSYS 下 PATH 的 find 可能是 Unix 版本

exit /b !errorlevel!

