# Bring an already-open DeepTutor window to the foreground.
#
# Why this exists: the frontend is a Next.js site served locally and (in this
# environment) is shown through Edge's "app mode" window, which has no
# single-instance behaviour of its own - each --app= launch creates another
# window. The launcher calls this first, and only opens a new window when
# nothing was found.
#
# Exit codes: 0 = an existing window was focused, 1 = none found.

$ErrorActionPreference = 'SilentlyContinue'

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class WinFocus {
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint procId);
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
}
"@

function Focus-Window([IntPtr]$handle) {
    if ($handle -eq [IntPtr]::Zero) { return $false }
    if ([WinFocus]::IsIconic($handle)) { [WinFocus]::ShowWindow($handle, 9) | Out-Null }  # SW_RESTORE

    # SetForegroundWindow only works from the foreground thread; briefely attach
    # to the current foreground thread to make the call legal.
    $fg = [WinFocus]::GetForegroundWindow()
    $fgPid = 0
    $fgThread = [WinFocus]::GetWindowThreadProcessId($fg, [ref]$fgPid)
    $myThread = [WinFocus]::GetCurrentThreadId()
    $attached = $false
    if ($fgThread -ne $myThread) { $attached = [WinFocus]::AttachThreadInput($fgThread, $myThread, $true) }
    [WinFocus]::BringWindowToTop($handle) | Out-Null
    $ok = [WinFocus]::SetForegroundWindow($handle)
    if ($attached) { [WinFocus]::AttachThreadInput($fgThread, $myThread, $false) | Out-Null }
    return $ok
}

# Edge app windows carry the page title ("DeepTutor"). Restrict to browsers so a
# terminal or editor that merely mentions the name is never touched.
$browserNames = @('msedge', 'chrome', 'brave', 'firefox')

$candidates = Get-Process | Where-Object {
    $browserNames -contains $_.ProcessName -and
    $_.MainWindowHandle -ne 0 -and
    $_.MainWindowTitle -like '*DeepTutor*'
} | Sort-Object StartTime

foreach ($proc in $candidates) {
    if (Focus-Window $proc.MainWindowHandle) {
        Write-Output ("focused {0} (pid {1})" -f $proc.MainWindowTitle, $proc.Id)
        exit 0
    }
}

# Fallback: match by window class via EnumWindows is overkill here; if no browser
# window was found we simply report "none".
exit 1
