@echo off
rem Steps the Python deploy cannot do itself when it runs inside a sandbox that
rem only lets it write inside the workspace: copy the icon into %LOCALAPPDATA%
rem and repoint the desktop shortcut. Safe to re-run.
setlocal
cd /d "%~dp0.."
set "SRC=%CD%\brand\deeptutor-e-v1.ico"
set "DST=%LOCALAPPDATA%\DeepTutor\deeptutor-e-v1.ico"
set "LNK=%USERPROFILE%\Desktop\DeepTutor.lnk"
if not exist "%SRC%" (
  echo [icon] missing "%SRC%" - run: .venv\Scripts\python.exe tools\dt-icon-build.py
  exit /b 1
)
copy /Y "%SRC%" "%DST%" >nul || (echo [icon] copy failed & exit /b 1)
echo [icon] installed "%DST%"
if exist "%LNK%" (
  powershell.exe -NoProfile -Command "$s=New-Object -ComObject WScript.Shell; $l=$s.CreateShortcut('%LNK%'); $l.IconLocation='%DST%,0'; $l.Save()" || (echo [icon] shortcut update failed & exit /b 1)
  echo [icon] shortcut icon -^> "%DST%,0"
)
".venv\Scripts\python.exe" tools\dt-icon-deploy.py check
