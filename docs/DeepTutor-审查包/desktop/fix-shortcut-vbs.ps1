$ws = New-Object -ComObject WScript.Shell
$dtHome = 'C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home'
$lnkPath = 'C:\Users\gao\Desktop\DeepTutor.lnk'

$s = $ws.CreateShortcut($lnkPath)
$s.TargetPath = 'C:\Windows\System32\wscript.exe'
$s.Arguments = '"' + (Join-Path $dtHome 'desktop\launch-desktop.vbs') + '"'
$s.WorkingDirectory = Join-Path $dtHome 'desktop'
$s.WindowStyle = 7
$s.IconLocation = 'C:\Users\gao\AppData\Local\DeepTutor\deeptutor-v3.ico,0'
$s.Description = 'DeepTutor desktop client'
$s.Save()

$r = $ws.CreateShortcut($lnkPath)
Write-Output ("target={0}`nargs={1}`nworkdir={2}`nstyle={3}`nicon={4}" -f $r.TargetPath, $r.Arguments, $r.WorkingDirectory, $r.WindowStyle, $r.IconLocation)
