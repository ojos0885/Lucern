' 静默启动 DeepTutor 本地 embedding 服务（无窗口）
Option Explicit
Dim fso, sh, baseDir, cmdPath
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
cmdPath = fso.BuildPath(baseDir, "start-embed.cmd")
sh.Run "cmd /c """ & cmdPath & """", 0, False
