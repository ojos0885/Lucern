@echo off
rem Stop the local GPU embedding server (port 8123).
setlocal
set "PORT=8123"
powershell -NoProfile -Command "$p = (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue).OwningProcess; if ($p) { Stop-Process -Id $p -Force; Write-Output ('stopped local-embed pid ' + $p) } else { Write-Output 'local-embed not running' }"
exit /b 0
