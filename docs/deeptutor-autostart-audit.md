# DeepTutor 开机自启动排查报告（只读）

- 排查时间：2026-10-29（系统最后启动 2026-10-28 20:43:17；交互登录约 23:35–23:36）
- 操作性质：只读（reg query / schtasks /query / Get-Service / Get-CimInstance / 读文件），未修改、未删除、未禁用任何项
- 结论：**DeepTutor 的自启动项共 3 个，全部来自"用户启动文件夹"快捷方式，均无禁用记录（视为启用）**

## 七类逐项结论

| 类别 | 条目名 | 命令/目标 | 是否 DeepTutor 相关 | 启用状态 | 证据来源 |
|---|---|---|---|---|---|
| 1 注册表 HKCU\...\Run | OneDrive | `"C:\Program Files\Microsoft OneDrive\OneDrive.exe" /background` | 否 | 启用 | `reg.exe query HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| 1 注册表 HKCU\...\Run | MicrosoftEdgeAutoLaunch_51334AC4… | `"…\msedge.exe" --win-session-start` | 否 | 启用 | 同上 |
| 1 HKCU\...\RunOnce | （无值） | — | 未发现 | — | 同上 |
| 1 HKLM\...\Run（64 位） | SecurityHealth / RtkAudUService / ACE-Tray | `%windir%\system32\SecurityHealthSystray.exe` 等 | 否 | 启用 | `reg.exe query HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run` |
| 1 HKLM\...\RunOnce（64 位） | （无值） | — | 未发现 | — | 同上 |
| 1 HKLM\...\WOW6432Node\...\Run | Adobe CCXProcess / F5_SAM_Client | `CCXProcess.exe`；`f5fpclientW.exe /autolaunch` | 否 | 启用 | `reg query HKLM\SOFTWARE\WOW6432Node\...\Run` |
| 1 HKLM\...\WOW6432Node\...\RunOnce | （无值） | — | 未发现 | — | 同上 |
| 1 HKCU\...\WOW6432Node\...\Run | 注册表键不存在 | — | 未发现 | — | `reg query` 返回 "unable to find" |
| 1 备注：Run\LenovoDisabled 子键 | Steam/EpicGames/QQBrowser/QuarkUpdater×3/BaiduNetdisk | 值均以 `rem|` 前缀保存（联想"已禁用项"仓库，不参与启动） | 否 | 不生效 | `reg query ...\Run /s` |
| 2 启动文件夹（用户） | DeepTutor-Autostart.lnk | `wscript.exe "…\deeptutor-home\start-hidden.vbs"` → `desktop\fast-start.cmd` → uvicorn:8001 + node:3782 | **是** | 启用（无 StartupApproved 记录） | WScript.Shell 解析 + `start-hidden.vbs` |
| 2 启动文件夹（用户） | DeepTutor-Embedding.lnk | `wscript.exe "…\deeptutor-home\local-embed\start-embed-hidden.vbs"` → `start-embed.cmd` → :8123 | **是** | 启用（无禁用记录） | 同上 + `local-embed\start-embed.cmd` |
| 2 启动文件夹（用户） | DeepTutor-Splash.lnk | `…\deeptutor-home\desktop\start-splash.cmd`（windowStyle=7，隐藏） | **是** | 启用（无禁用记录） | WScript.Shell 解析 + `desktop\start-splash.cmd` |
| 2 启动文件夹（用户） | watermarks-remover.lnk | `…\watermarks-remover\start-service.vbs` | 否（其他项目） | 启用 | WScript.Shell 解析 |
| 2 启动文件夹（公共） | 仅 `desktop.ini` | — | 未发现 | — | `ls C:\ProgramData\...\Startup` |
| 3 任务计划 | 全量 301 个任务 | 在 `/query /fo LIST /v` 全部字段（含 "Task To Run"）grep `deeptutor|lucern-home|start-hidden|launch-deeptutor|silent-start` → **0 命中** | **未发现** | — | `schtasks.exe /query /fo LIST /v`（仅 `\Microsoft\Windows\EDP\EDP App Launch Task` 因含 "Launch" 被宽匹配，非 DeepTutor） |
| 4 服务 | Get-Service / Win32_Service 按 name/display/PathName 过滤 `deeptutor|tutor` | — | **未发现** | — | `Get-Service` + `Get-CimInstance Win32_Service` |
| 5 StartupApproved (HKCU\...\Run) | 键存在，**0 个值** | — | 无 DeepTutor 记录 | 无禁用标记 | `Get-Item .GetValueNames()` |
| 5 StartupApproved (HKCU\...\StartupFolder) | 键存在，**0 个值** | — | 无 DeepTutor 记录 → 3 个 lnk 均按"启用"处理 | 无禁用标记 | 同上 |
| 5 StartupApproved (HKLM\...\Run) | SecurityHealth | `04 00 00 00 00 00 00 00 00 00 00` | 否 | 启用（首字节 04） | `reg query` |
| 6 应用自身自启开关 | `data/user/settings/*.json|*.yaml`（interface.json、system.json、main.yaml 等）grep `autostart|auto_start|launch_at_login|run_at_startup|start_on_boot|auto_launch|startup` | — | **未发现**（无此类字段；`system.json` 仅有 backend_port=8001 / frontend_port=3782） | — | grep + 读取文件 |
| 6 说明 | 自启由安装脚本写入启动文件夹：`desktop\install-embed-autostart.ps1`、`desktop\install-splash-autostart.ps1` | 不写入任何配置字段 | 是（机制来源） | — | 读取脚本 |
| 7 当前进程 | PID 44460 / 54856 `pythonw.exe -m uvicorn deeptutor.api.main:app --host 0.0.0.0 --port 8001 …` | 启动于 2026-10-29 04:26:49 | **是** | 运行中 | `Get-CimInstance Win32_Process`（未遇权限拒绝） |
| 7 当前进程 | PID 34968 / 55764 `deeptutor-home\node\node.exe data\user\runtime\web\server.js` | 启动于 04:26:49（Next :3782） | **是** | 运行中 | 同上 |
| 7 当前进程 | PID 34692 / 28864 `pythonw.exe -u …\local-embed\server.py` | 启动于 2026-10-28 23:36:01 | **是** | 运行中（:8123） | 同上 |
| 7 当前进程 | PID 44752 / 44312 `pythonw.exe …\desktop\splash-server.py` | 启动于 04:26:20 | **是** | 运行中（:8099） | 同上 |
| 7 当前进程（无关） | watermarks-remover `python app.py --no-open`；Adobe CC `node.exe main.js`；codex `host-daemon.mjs` | — | 否 | 运行中 | 同上 |

## 结论段

**DeepTutor 相关自启动项共 3 条，全部在 `%APPDATA%\...\Startup`：**

1. `DeepTutor-Autostart.lnk` → `start-hidden.vbs` → `desktop\fast-start.cmd`（拉 uvicorn:8001 + Next:3782）— 启用
2. `DeepTutor-Embedding.lnk` → `local-embed\start-embed-hidden.vbs` → `start-embed.cmd`（拉 :8123）— 启用
3. `DeepTutor-Splash.lnk` → `desktop\start-splash.cmd`（拉 splash :8099）— 启用

其余全部**未发现**：Run/RunOnce（HKCU+HKLM+WOW6432Node）无 DeepTutor 条目、无 DeepTutor 任务计划、无 DeepTutor 服务、应用配置中无 autostart 类字段。StartupApproved 下 HKCU 两个键**均无任何值**，即 3 个 lnk 都没有被"任务管理器→启动"禁用过（首字节不存在 03/07；不确定值无，无需解读）。**已确认无 `deeptutor.exe` 常驻进程**（当前是按 fast-start 方式直接起 pythonw/node，而非 `deeptutor.exe start --detach`）。

## 进程归属（与自启动项的对应关系）

- 系统启动 20:43:17，交互登录约 23:35–23:36（同期 Run 键程序 ChatGPT.exe 23:35:38、CCXProcess 23:35:57、LegionZone 23:36:44 启动）。
- `local-embed/server.py` 启动于 **23:36:01**，与登录时刻吻合 → **可判定由 `DeepTutor-Embedding.lnk` 在登录时拉起**。
- splash（04:26:20）、uvicorn/node（04:26:49）**不是登录时拉起的**：`data/launcher.log` 末段为 `[ 4:26:19.76] launcher start / backend=8001(free) frontend=3782(free) splash=8099(free)` → 这批进程来自**手动运行桌面启动器**（`launch-deeptutor.vbs` 或 `desktop\` 启动脚本）。因此 `DeepTutor-Autostart.lnk`、`DeepTutor-Splash.lnk` 在本次登录**没有留下生效证据**（可能在登录前已被启动、被跳过，或启动后退出），仅有注册记录。

## 可疑/冗余点（仅指出，未改动）

1. **同一条启动链有三个入口**：`DeepTutor-Autostart.lnk`（fast-start）、`DeepTutor-Splash.lnk`（splash）、以及桌面 `launch-deeptutor.vbs`/`desktop\launch-desktop.cmd`（也会跑 fast-start + splash）。开机自启 + 用户双击启动器会走同一套脚本。
2. **重复拉起防护不一致**：`desktop\fast-start.cmd` 有 `:listening` 端口探测（已在监听则跳过），`local-embed\start-embed.cmd` 有 `netstat … LISTENING` 防护；但 `desktop\start-splash.cmd` **无任何防护**，每次调用都 `start "" /b "%PY%" splash-server.py`。若 `DeepTutor-Splash.lnk` 在登录时已起 8099，用户再双击启动器又起一次，可能出现 8099 端口争用/重复 pythonw 进程。
3. **`desktop\install-splash-autostart.ps1` 内部自相矛盾**：先把 `$s.TargetPath` 设为 `wscript.exe`，随后又覆盖为 `desktop\start-splash.cmd`（最终 lnk 实际指向 `.cmd`，已被解析确认）。该脚本若再运行一次，lnk 会被重写成同样形状——功能上目前正常，但脚本逻辑易误读。
4. **公共启动文件夹干净**（仅 desktop.ini），无系统级 DeepTutor 自启；无服务/任务计划，故不存在"任务计划 + Run 键"双拉起的情况。

## 复核命令（只读，可重复执行）

```powershell
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
schtasks /query /fo LIST /v | findstr /i "deeptutor lucern-home"
Get-Service | Where-Object Name -match 'deeptutor|tutor'
Get-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder" | % { $_.GetValueNames() }
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='node.exe'" | Select ProcessId,CreationDate,CommandLine
```
