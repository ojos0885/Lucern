@echo off
rem Stop backend (8001) and frontend (3782) started by fast-start.cmd.
rem The embedding service (8123) and splash server (8099) are left running on purpose:
rem they are cheap, and keeping them warm is what makes the next launch instant.
setlocal
powershell -NoProfile -Command "foreach ($p in 8001,3782) { $c = Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue; foreach ($x in $c) { try { Stop-Process -Id $x.OwningProcess -Force -ErrorAction Stop; Write-Output ('stopped port ' + $p + ' pid ' + $x.OwningProcess) } catch { Write-Output ('could not stop port ' + $p + ': ' + $_.Exception.Message) } } }"
exit /b 0
