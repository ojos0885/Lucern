@echo off
rem T9/K5: one-click "back up my learning data now".
rem Produces backups\DeepTutor-backup-<timestamp>.zip and verifies it immediately.
setlocal
set "HOME_DIR=%~dp0..\"
for %%I in ("%HOME_DIR%") do set "HOME_DIR=%%~fI\"
set "PYTHONIOENCODING=utf-8"
set "DEEPTUTOR_HOME=%HOME_DIR%"
rem 自动化调用时设置 DT_NO_PAUSE=1 可跳过暂停，便于脚本/测试反复执行
if not defined DT_NO_PAUSE set "DT_PAUSE=pause"

echo 正在打包学习数据…
"%HOME_DIR%.venv\Scripts\python.exe" "%HOME_DIR%tools\dt-backup.py" export
if errorlevel 1 (
  echo.
  echo 备份失败，请把上面的错误信息发给维护者。
  %DT_PAUSE%
  pause
  exit /b 1
)

echo.
echo 正在校验刚才的备份…
for /f "delims=" %%Z in ('dir /b /o-d "%HOME_DIR%backups\DeepTutor-backup-*.zip"') do (
  set "LATEST=%HOME_DIR%backups\%%Z"
  goto :verify
)
:verify
"%HOME_DIR%.venv\Scripts\python.exe" "%HOME_DIR%tools\dt-backup.py" verify "%LATEST%"
echo.
echo 备份文件：%LATEST%
%DT_PAUSE%
exit /b 0
