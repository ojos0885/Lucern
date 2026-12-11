' Start DeepTutor backend+frontend silently in the background (no browser).
' Used by the Windows "Startup" folder shortcut so the service is already warm
' when the user clicks the desktop icon.
'
' fast-start.cmd skips the Python CLI wrapper (which re-imports the whole app
' twice before uvicorn is even spawned) and starts the backend and the Next
' server in parallel: ~15 s instead of ~40 s.
Option Explicit

Dim sh, fso, home, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

home = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = home

cmd = "cmd /c """ & home & "\desktop\fast-start.cmd"""
sh.Run cmd, 0, False

