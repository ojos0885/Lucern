$ErrorActionPreference = 'Stop'
$dt = 'C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home'
$startup = [Environment]::GetFolderPath('Startup')
$lnk = Join-Path $startup 'DeepTutor-Splash.lnk'
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = 'C:\Windows\System32\wscript.exe'
$s.Arguments = '//nologo'
$s.TargetPath = "$dt\desktop\start-splash.cmd"
$s.WindowStyle = 7
$s.WorkingDirectory = "$dt\desktop"
$s.IconLocation = 'C:\Users\gao\AppData\Local\DeepTutor\deeptutor-v3.ico,0'
$s.Description = 'DeepTutor splash server (background)'
$s.Save()
Write-Output ("created {0}" -f $lnk)
$r = $ws.CreateShortcut($lnk)
Write-Output ("target={0} window={1}" -f $r.TargetPath, $r.WindowStyle)
