' Launch the DeepTutor desktop client without flashing a console window.
'
' Double-clicking launch-desktop.cmd directly always shows a black console frame
' for a moment (the .cmd has to run powershell/tasklist probes).  Running it
' through WScript with window style 0 keeps that console invisible from the
' very first frame, and the only thing the user sees is the client window.
Option Explicit

Dim sh, fso, here, launcher
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

here = fso.GetFolder(fso.GetParentFolderName(WScript.ScriptFullName)).Path
launcher = fso.BuildPath(here, "launch-desktop.cmd")

If Not fso.FileExists(launcher) Then
    MsgBox "找不到启动脚本： " & vbCrLf & launcher, 16, "DeepTutor"
    WScript.Quit 1
End If

sh.CurrentDirectory = here
sh.Run "cmd /c """ & launcher & """ hidden", 0, False
