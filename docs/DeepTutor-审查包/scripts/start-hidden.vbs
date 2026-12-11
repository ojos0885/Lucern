' Start DeepTutor backend+frontend silently in the background (no browser).
' Used by the Windows "Startup" folder shortcut so the service is up after login.
Option Explicit

Dim sh, fso, home, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

home = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = home

cmd = "cmd /c """ & home & "\silent-start.cmd"""
sh.Run cmd, 0, False
