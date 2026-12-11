param(
  [string]$ShortcutDirectory = [Environment]::GetFolderPath('Desktop')
)

$ws = New-Object -ComObject WScript.Shell
$dtHome = Split-Path -Parent $PSScriptRoot
$desktopDir = (Get-Item -LiteralPath $ShortcutDirectory -ErrorAction Stop).FullName
$lnkPath = Join-Path $desktopDir 'Lucern.lnk'
$iconPath = Join-Path $dtHome 'lucern.ico'
if (-not (Test-Path $iconPath)) {
  $iconPath = Join-Path $dtHome 'deeptutor-e-v1.ico'
}

$s = $ws.CreateShortcut($lnkPath)
$nativeLauncher = Join-Path $PSScriptRoot 'desktop_launch.py'
$pythonw = Join-Path $dtHome '.venv\Scripts\pythonw.exe'
$managedElectron = Join-Path $PSScriptRoot 'native\runtime.json'
$localElectron = Join-Path $PSScriptRoot 'node_modules\electron\dist\electron.exe'
if ((Test-Path -LiteralPath $nativeLauncher -PathType Leaf) -and
    (Test-Path -LiteralPath $pythonw -PathType Leaf) -and
    ((Test-Path -LiteralPath $managedElectron -PathType Leaf) -or
     (Test-Path -LiteralPath $localElectron -PathType Leaf))) {
  # Native installations must acquire Electron's instance lock before starting services.
  $s.TargetPath = $pythonw
  $s.Arguments = '-E -s -S -B -X utf8 "' + $nativeLauncher + '"'
} else {
  $s.TargetPath = (Join-Path $env:WINDIR 'System32\wscript.exe')
  $s.Arguments = '"' + (Join-Path $PSScriptRoot 'launch-desktop.vbs') + '"'
}
$s.WorkingDirectory = Join-Path $dtHome 'desktop'
$s.WindowStyle = 1
$s.IconLocation = ($iconPath + ',0')
$s.Description = 'Lucern · 澄灯'
$s.Save()

foreach ($legacy in @('DeepTutor.lnk', 'TARN.lnk')) {
  $oldPath = Join-Path $desktopDir $legacy
  if (Test-Path $oldPath) {
    $old = $ws.CreateShortcut($oldPath)
    if ($old.Arguments -like '*launch-desktop.vbs*') {
      Remove-Item $oldPath -Force -ErrorAction SilentlyContinue
    }
  }
}

$r = $ws.CreateShortcut($lnkPath)
Write-Output ("target={0}`nargs={1}`nworkdir={2}`nstyle={3}`nicon={4}`ndesc={5}" -f $r.TargetPath, $r.Arguments, $r.WorkingDirectory, $r.WindowStyle, $r.IconLocation, $r.Description)
