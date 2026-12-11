$ws = New-Object -ComObject WScript.Shell
$dtHome = 'C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home'
$startup = [Environment]::GetFolderPath('Startup')
$lnk = Join-Path $startup 'DeepTutor-Embedding.lnk'
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = 'C:\Windows\System32\cmd.exe'
$s.Arguments = '/c ""' + (Join-Path $dtHome 'local-embed\start-embed.cmd') + '""'
$s.WorkingDirectory = $dtHome
$s.WindowStyle = 7
$s.Description = 'DeepTutor local embedding service (GPU)'
$s.IconLocation = 'C:\Users\gao\AppData\Local\DeepTutor\deeptutor-v3.ico,0'
$s.Save()
$r = $ws.CreateShortcut($lnk)
Write-Output ("{0}`n  target={1}`n  args={2}`n  style={3}" -f $lnk, $r.TargetPath, $r.Arguments, $r.WindowStyle)
