# Run the actual installed Electron app with a fresh, non-ASCII user path.
$ErrorActionPreference = 'Stop'
$desktop = (Resolve-Path "$PSScriptRoot/../..").Path
$installer = @(Get-ChildItem "$desktop/out/*-Setup.exe")
if ($installer.Count -ne 1) { throw 'Expected exactly one Windows installer' }
$root = Join-Path $env:TEMP "DeepTutor 安装 smoke $([guid]::NewGuid().ToString('N').Substring(0, 8))"
$install = Join-Path $root 'installed app'
$userRoot = Join-Path $root 'user data'
New-Item -ItemType Directory -Path $install, $userRoot -Force | Out-Null
# A custom destination may already contain unrelated files of the same types.
$sentinel = Join-Path $install 'keep-user-file.dll'
Set-Content $sentinel 'unrelated user file'
$oldPath = $env:PATH
$oldHome = $env:OPEN_DEEPTUTOR_TEST_HOME
$appProcess = $null
$log = Join-Path $userRoot 'logs/runtime.log'
try {
    Write-Host 'Installing into a path containing spaces and Chinese characters...'
    $failDiag = Join-Path $env:TEMP 'lucern-install-error.txt'
    if (Test-Path -LiteralPath $failDiag) { Remove-Item -LiteralPath $failDiag -Force -ErrorAction SilentlyContinue }
    $setup = Start-Process $installer[0].FullName -ArgumentList @('/S', "/D=$install") -Wait -PassThru
    if ($setup.ExitCode -ne 0) {
        $diag = if (Test-Path -LiteralPath $failDiag) { Get-Content -LiteralPath $failDiag -Raw } else { '(no diagnostic written)' }
        throw "Installer exited with $($setup.ExitCode); diag=$diag"
    }
    $exe = Join-Path $install 'Lucern.exe'
    if (!(Test-Path $exe) -or !(Test-Path $sentinel)) { throw 'Install did not preserve the destination' }
    $sumsPath = Join-Path $desktop 'out/SHA256SUMS.txt'
    if (!(Test-Path -LiteralPath $sumsPath)) { throw 'Missing SHA256SUMS.txt in out/' }
    $sumsText = Get-Content -LiteralPath $sumsPath -Raw
    $expectedInstallerHash = (Get-FileHash -LiteralPath $installer[0].FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($sumsText -notmatch ("(?m)^" + [regex]::Escape($expectedInstallerHash) + "\s+" + [regex]::Escape($installer[0].Name) + "$")) {
        throw "SHA256SUMS.txt missing or mismatched entry for $($installer[0].Name)"
    }
    $portableZip = @(Get-ChildItem "$desktop/out/*-Portable.zip")
    if ($portableZip.Count -eq 1) {
        $expectedPortableHash = (Get-FileHash -LiteralPath $portableZip[0].FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($sumsText -notmatch ("(?m)^" + [regex]::Escape($expectedPortableHash) + "\s+" + [regex]::Escape($portableZip[0].Name) + "$")) {
            throw "SHA256SUMS.txt missing or mismatched entry for $($portableZip[0].Name)"
        }
    }
    $schemeRegPath = 'Registry::HKEY_CURRENT_USER\Software\Classes\lucern'
    if (!(Test-Path -LiteralPath $schemeRegPath)) { throw 'Missing HKCU\Software\Classes\lucern URI registration' }
    $schemeCmd = (Get-ItemProperty -LiteralPath "$schemeRegPath\shell\open\command" -ErrorAction Stop).'(default)'
    if ($schemeCmd -notmatch [regex]::Escape($exe)) { throw "HKCU\Software\Classes\lucern command does not point to ${exe}: $schemeCmd" }
    $legalSource = (Resolve-Path "$desktop/../..").Path
    foreach ($name in @('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md')) {
        $expected = (Get-FileHash -LiteralPath (Join-Path $legalSource $name)).Hash
        $appFile = Join-Path $install "resources/app/$name"
        if ((Get-FileHash -LiteralPath $appFile).Hash -ne $expected) { throw "Installed $name differs from its source" }
        if ($name -ne 'LICENSE' -and (Get-FileHash -LiteralPath (Join-Path $install $name)).Hash -ne $expected) {
            throw "Installer did not include the complete $name"
        }
    }
    $env:OPEN_DEEPTUTOR_TEST_HOME = $userRoot
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
    Write-Host 'Starting the installed app with no developer tools on PATH...'
    $appProcess = Start-Process $exe -PassThru
    $deadline = (Get-Date).AddMinutes(10)
    $backend = $null
    $frontend = $null
    do {
        if ($appProcess.HasExited) { throw "App exited early: $($appProcess.ExitCode)" }
        if (Test-Path $log) {
            $text = Get-Content $log -Raw
            if ($text -match 'UnicodeEncodeError|Desktop startup failed:') { throw "Installed app failed to start:`n$text" }
            if ($text -match 'Uvicorn running on (http://127\.0\.0\.1:\d+)') { $backend = $Matches[1] }
            if ($text -match 'Local:\s+(http://127\.0\.0\.1:\d+)') { $frontend = $Matches[1] }
        }
        if ($backend -and $frontend) {
            try {
                $health = Invoke-WebRequest "$backend/health/ready" -TimeoutSec 5 -UseBasicParsing
                $page = Invoke-WebRequest $frontend -TimeoutSec 5 -UseBasicParsing
                $proxy = Invoke-WebRequest "$frontend/api/settings/ui" -TimeoutSec 5 -UseBasicParsing
                if ($health.StatusCode -eq 200 -and $page.Content -match 'Lucern|TARN|DeepTutor' -and $proxy.StatusCode -eq 200) { break }
            } catch { }
        }
        if ((Get-Date) -gt $deadline) { throw "Installed app did not become ready. Runtime log:`n$text" }
        Start-Sleep -Seconds 2
    } while ($true)

    # ADR-A2 C-10: Overwrite-install while app is running must trigger --quit-if-running cleanly.
    Write-Host 'UI and API are ready. Verifying --quit-if-running overwrite upgrade and clean shutdown...'
    $upgradeSetup = Start-Process $installer[0].FullName -ArgumentList @('/S', "/D=$install") -Wait -PassThru
    if ($upgradeSetup.ExitCode -ne 0) { throw "Overwrite installer exited with $($upgradeSetup.ExitCode)" }
    if (!$appProcess.WaitForExit(15000)) { throw 'Running app survived overwrite installer --quit-if-running' }
    $cleanMarker = Join-Path $userRoot 'workspace/data/user/.runtime/clean-shutdown.json'
    if (Test-Path $cleanMarker) {
        $cleanObj = Get-Content $cleanMarker -Raw | ConvertFrom-Json
        if ($cleanObj.clean -ne $true) { throw "Expected clean-shutdown.json clean=true after graceful quit" }
    }
    foreach ($url in @($frontend, "$backend/health/ready")) {
        $responded = $false
        try { Invoke-WebRequest $url -TimeoutSec 3 -UseBasicParsing | Out-Null; $responded = $true } catch { }
        if ($responded) { throw "Service survived app exit: $url" }
    }
    $data = Join-Path $userRoot 'workspace/data/user/settings/interface.json'
    if (!(Test-Path $data)) { throw 'App did not initialize its user data' }
    $modelSentinel = Join-Path $userRoot 'workspace/data/model_cache/smoke-model.gguf'
    $usersSentinel = Join-Path $userRoot 'workspace/data/users/smoke-user.json'
    New-Item -ItemType Directory -Path (Split-Path -Parent $modelSentinel), (Split-Path -Parent $usersSentinel) -Force | Out-Null
    Set-Content -LiteralPath $modelSentinel -Value 'synthetic-model' -Encoding UTF8
    Set-Content -LiteralPath $usersSentinel -Value '{"smoke":true}' -Encoding UTF8
    Start-Process (Join-Path $install 'Uninstall Lucern.exe') -ArgumentList '/S' -Wait | Out-Null
    $deadline = (Get-Date).AddSeconds(30)
    while ((Test-Path $exe) -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 1 }
    if (Test-Path $exe) { throw 'Uninstall left the app executable behind' }
    if (Test-Path -LiteralPath $schemeRegPath) { throw 'Uninstall left HKCU\Software\Classes\lucern behind' }
    foreach ($name in @('NOTICE', 'THIRD_PARTY_NOTICES.md')) {
        if (Test-Path -LiteralPath (Join-Path $install $name)) { throw "Uninstall left $name behind" }
    }
    if (!(Test-Path $sentinel) -or !(Test-Path $data) -or !(Test-Path $modelSentinel) -or !(Test-Path $usersSentinel)) {
        throw 'Uninstall removed user files, learning data, workspace/data/users, or workspace/data/model_cache'
    }
    Write-Host 'PASS: Windows install, first launch, UI/API, graceful overwrite upgrade, and uninstall preserve user data.'
} finally {
    if ($appProcess -and !$appProcess.HasExited) {
        & "$env:SystemRoot/System32/taskkill.exe" /PID $appProcess.Id /T /F | Out-Null
    }
    $env:PATH = $oldPath
    $env:OPEN_DEEPTUTOR_TEST_HOME = $oldHome
    if (Test-Path $log) { Copy-Item $log "$desktop/.local/windows-x64/installed-app.log" -Force }
}
