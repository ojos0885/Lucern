' DeepTutor 桌面启动器
' 双击后：静默启动后台服务（8001 后端 / 3782 前端）→ 等它就绪 → 自动打开浏览器
' 如果服务已经在运行，则只打开浏览器，不重复启动
Option Explicit

Dim fso, sh, baseDir, url, splash, logPath, i
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
url     = "http://127.0.0.1:3782"
splash  = "http://127.0.0.1:8001/starting"
logPath = fso.BuildPath(baseDir, "data\shortcut-start.log")

' 已经在运行 → 直接开浏览器（有启动进度页就先看进度页）
If IsUp(url) Then
    If IsUp(splash) Then
        sh.Run splash, 1, False
    Else
        sh.Run url, 1, False
    End If
    WScript.Quit 0
End If

' 静默启动（隐藏窗口，detached 后台运行）
sh.Run "cmd /c """ & fso.BuildPath(baseDir, "silent-start.cmd") & """", 0, True

' 后端一起来就打开启动进度页（预热进度可见），页面会自己跳到前端
For i = 1 To 90
    WScript.Sleep 1000
    If IsUp(splash) Then
        sh.Run splash, 1, False
        WScript.Quit 0
    End If
Next

' 后端没起来就别开空页面，退回到前端检查
If IsUp(url) Then
    sh.Run url, 1, False
    WScript.Quit 0
End If

MsgBox "DeepTutor 启动超时（等待 90 秒仍未就绪）。" & vbCrLf & vbCrLf & _
       "请查看日志排查：" & vbCrLf & logPath, 48, "DeepTutor"

Function IsUp(u)
    Dim http, code
    IsUp = False
    On Error Resume Next
    Set http = CreateObject("MSXML2.XMLHTTP.6.0")
    If Err.Number <> 0 Then
        Err.Clear
        Set http = CreateObject("MSXML2.XMLHTTP")
    End If
    If Err.Number <> 0 Then
        Err.Clear
        Exit Function
    End If
    http.Open "GET", u, False
    http.Send
    If Err.Number = 0 Then
        code = http.Status
        If code >= 200 And code < 500 Then IsUp = True
    End If
    Err.Clear
    On Error GoTo 0
End Function
