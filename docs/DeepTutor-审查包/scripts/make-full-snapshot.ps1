# 生成「完整离线快照」压缩包（含 venv / 模型 / node / 数据）
#
# 审查包（DeepTutor-审查包）是文本包，几 MB，适合直接发给审查者；
# 这个脚本产出的是「能拷到另一台机器直接跑」的完整快照，约 3.x GB。
#
# 用法：
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File make-full-snapshot.ps1
#
# 产物：..\DeepTutor-full-snapshot-<yyyyMMdd-HHmm>.zip

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$zip = Join-Path (Split-Path -Parent $root) "DeepTutor-full-snapshot-$stamp.zip"

# 打包内容：只排除缓存与运行时垃圾，保留可运行的完整环境
$items = @(
    '.venv',
    '.cache',
    'node',
    'data',
    'backup',
    'local-embed',
    'patches',
    'uv.exe', 'uvw.exe', 'uvx.exe',
    'silent-start.cmd', 'start-hidden.vbs', 'launch-deeptutor.vbs',
    '启动DeepTutor.cmd', '停止DeepTutor.cmd',
    'deeptutor-v3.ico'
) | ForEach-Object { Join-Path $root $_ } | Where-Object { Test-Path $_ }

# 明确排除：torch 编译缓存、临时探测脚本、日志滚动
$exclude = @('torchinductor_*', 'tmp-*', '*.log', '__pycache__', '.uv-cache')

Write-Host "打包 $($items.Count) 项到：$zip"
Write-Host "（3 GB 级别，Compress-Archive 较慢，请耐心等待；如需更快请装 7-Zip 后改用 7z a -mx1）"

$tmp = Join-Path $env:TEMP "dt-snapshot-$stamp"
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
New-Item -ItemType Directory -Path $tmp | Out-Null

foreach ($item in $items) {
    $name = Split-Path $item -Leaf
    Write-Host "  copying $name ..."
    if ((Get-Item $item).PSIsContainer) {
        robocopy $item (Join-Path $tmp $name) /E /XD $exclude /XF $exclude /NFL /NDL /NJH /NJS /NP | Out-Null
    } else {
        Copy-Item $item (Join-Path $tmp $name)
    }
}

Compress-Archive -Path (Join-Path $tmp '*') -DestinationPath $zip -CompressionLevel Fastest
Remove-Item $tmp -Recurse -Force

$size = [math]::Round((Get-Item $zip).Length / 1GB, 2)
Write-Host "完成：$zip ($size GB)"
Write-Host "恢复：解压到任意路径，然后双击 启动DeepTutor.cmd（首次运行需确认 8123 上的 embedding 服务已起）"
