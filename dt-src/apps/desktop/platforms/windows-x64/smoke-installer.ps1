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
$oldHttpProxy = $env:HTTP_PROXY
$oldHttpsProxy = $env:HTTPS_PROXY
$oldAllProxy = $env:ALL_PROXY
$oldNoProxy = $env:NO_PROXY
$oldNoProxyLower = $env:no_proxy
$oldPythonUserBase = $env:PYTHONUSERBASE
$oldPythonStartup = $env:PYTHONSTARTUP
$oldVirtualEnv = $env:VIRTUAL_ENV
$oldCondaPrefix = $env:CONDA_PREFIX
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
        # Anti-0x80004005 gate: verify native Windows extraction into a realistic ~95-char
        # Downloads\Lucern-Windows-vX.Y.Z-Portable (1) prefix via both .NET and Shell zipfldr.
        Write-Host 'Verifying Portable.zip native extraction under realistic deep Downloads prefix...'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zipReader = [System.IO.Compression.ZipFile]::OpenRead($portableZip[0].FullName)
        try {
            $expectedZipFiles = @($zipReader.Entries | Where-Object { -not $_.FullName.EndsWith('/') }).Count
        } finally {
            $zipReader.Dispose()
        }
        $smokeTag = [guid]::NewGuid().ToString('N').Substring(0, 6)
        $portableDotNetDest = Join-Path $env:TEMP "Downloads\Lucern-Win-Portable (1)-$smokeTag"
        New-Item -ItemType Directory -Path $portableDotNetDest -Force | Out-Null
        $oldProgress = $ProgressPreference
        $ProgressPreference = 'SilentlyContinue'
        try {
            Expand-Archive -LiteralPath $portableZip[0].FullName -DestinationPath $portableDotNetDest -Force
            $dotNetFiles = @(Get-ChildItem -LiteralPath $portableDotNetDest -Recurse -File).Count
            if ($dotNetFiles -ne $expectedZipFiles) {
                throw "Expand-Archive file count mismatch: got $dotNetFiles, expected $expectedZipFiles"
            }
            if (!(Test-Path -LiteralPath (Join-Path $portableDotNetDest 'Lucern\Lucern.exe')) -or !(Test-Path -LiteralPath (Join-Path $portableDotNetDest 'Lucern\lucern.portable'))) {
                throw 'Portable.zip missing Lucern\Lucern.exe or Lucern\lucern.portable after Expand-Archive'
            }
        } finally {
            $ProgressPreference = $oldProgress
            Remove-Item -LiteralPath $portableDotNetDest -Recurse -Force -ErrorAction SilentlyContinue
        }

        $portableShellDest = Join-Path $env:TEMP "Downloads\Lucern-ShellZip (1)-$smokeTag"
        New-Item -ItemType Directory -Path $portableShellDest -Force | Out-Null
        try {
            $shellApp = New-Object -ComObject Shell.Application
            $zipNs = $shellApp.NameSpace($portableZip[0].FullName)
            $dstNs = $shellApp.NameSpace($portableShellDest)
            if ($null -ne $zipNs -and $null -ne $dstNs) {
                # 0x414 = FOF_SILENT (0x04) | FOF_NOCONFIRMATION (0x10) | FOF_NOERRORUI (0x400)
                $dstNs.CopyHere($zipNs.Items(), 0x414)
                $shellDeadline = (Get-Date).AddMinutes(10)
                do {
                    $shellFiles = @(Get-ChildItem -LiteralPath $portableShellDest -Recurse -File -ErrorAction SilentlyContinue).Count
                    if ($shellFiles -ge $expectedZipFiles) { break }
                    Start-Sleep -Seconds 3
                } while ((Get-Date) -lt $shellDeadline)
                if ($shellFiles -ne $expectedZipFiles) {
                    throw "Shell.Application (zipfldr.dll) extraction incomplete: got $shellFiles / $expectedZipFiles"
                }
                if (!(Test-Path -LiteralPath (Join-Path $portableShellDest 'Lucern\Lucern.exe'))) {
                    throw 'Portable.zip missing Lucern\Lucern.exe after Shell.Application extraction'
                }
            }
        } finally {
            Remove-Item -LiteralPath $portableShellDest -Recurse -Force -ErrorAction SilentlyContinue
        }
        Write-Host "PASS: Portable.zip extracted cleanly ($expectedZipFiles files) via both Expand-Archive and Shell.Application."
    }
    $schemeRegPath = 'Registry::HKEY_CURRENT_USER\Software\Classes\lucern'
    if (!(Test-Path -LiteralPath $schemeRegPath)) { throw 'Missing HKCU\Software\Classes\lucern URI registration' }
    $schemeCmd = (Get-ItemProperty -LiteralPath "$schemeRegPath\shell\open\command" -ErrorAction Stop).'(default)'
    if ($schemeCmd -notmatch [regex]::Escape($exe)) { throw "HKCU\Software\Classes\lucern command does not point to ${exe}: $schemeCmd" }
    $pdfProgIdPath = 'Registry::HKEY_CURRENT_USER\Software\Classes\Lucern.PDF'
    if (!(Test-Path -LiteralPath $pdfProgIdPath)) { throw 'Missing HKCU\Software\Classes\Lucern.PDF file association' }
    $pdfCmd = (Get-ItemProperty -LiteralPath "$pdfProgIdPath\shell\open\command" -ErrorAction Stop).'(default)'
    if ($pdfCmd -notmatch [regex]::Escape($exe)) { throw "HKCU\Software\Classes\Lucern.PDF command does not point to ${exe}: $pdfCmd" }
    $legalSource = (Resolve-Path "$desktop/../..").Path
    foreach ($name in @('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md')) {
        $expected = (Get-FileHash -LiteralPath (Join-Path $legalSource $name)).Hash
        $appFile = Join-Path $install "resources/app/$name"
        if ((Get-FileHash -LiteralPath $appFile).Hash -ne $expected) { throw "Installed $name differs from its source" }
        if ($name -ne 'LICENSE' -and (Get-FileHash -LiteralPath (Join-Path $install $name)).Hash -ne $expected) {
            throw "Installer did not include the complete $name"
        }
    }
    # Hostile cross-env matrix:
    # 1) Poisoned PYTHONUSERBASE + PYTHONSTARTUP + VIRTUAL_ENV / CONDA_PREFIX
    #    simulating a student machine with conflicting Python 3.12 / Conda packages.
    # 2) Dead system HTTP/HTTPS/ALL proxy with cleared NO_PROXY to verify Electron,
    #    Next.js, and FastAPI always bypass proxies for 127.0.0.1/localhost/::1.
    $poisonBase = Join-Path $root 'poisoned userbase'
    $poisonDirs = @(
        (Join-Path $poisonBase 'Python312\site-packages'),
        (Join-Path $poisonBase 'Lib\site-packages')
    )
    foreach ($pdir in $poisonDirs) {
        New-Item -ItemType Directory -Path $pdir -Force | Out-Null
        Set-Content -LiteralPath (Join-Path $pdir 'pydantic.py') -Value 'raise RuntimeError("POISONED_USER_SITE_PYDANTIC")' -Encoding UTF8
        Set-Content -LiteralPath (Join-Path $pdir 'sympy.py') -Value 'raise RuntimeError("POISONED_USER_SITE_SYMPY")' -Encoding UTF8
    }
    $poisonStartup = Join-Path $poisonBase 'poisoned_startup.py'
    Set-Content -LiteralPath $poisonStartup -Value 'raise RuntimeError("POISONED_PYTHONSTARTUP")' -Encoding UTF8

    $env:OPEN_DEEPTUTOR_TEST_HOME = $userRoot
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
    $env:HTTP_PROXY = 'http://127.0.0.1:9'
    $env:HTTPS_PROXY = 'http://127.0.0.1:9'
    $env:ALL_PROXY = 'http://127.0.0.1:9'
    Remove-Item Env:NO_PROXY, Env:no_proxy -ErrorAction SilentlyContinue
    $env:PYTHONUSERBASE = $poisonBase
    $env:PYTHONSTARTUP = $poisonStartup
    $env:VIRTUAL_ENV = $poisonBase
    $env:CONDA_PREFIX = $poisonBase
    Write-Host 'Starting the installed app with no developer tools on PATH, dead proxy, and poisoned PYTHONUSERBASE...'
    $appProcess = Start-Process $exe -PassThru
    # Restore PowerShell host proxy env immediately after spawn so Invoke-WebRequest probes
    # hit loopback directly while the already-spawned Lucern process tree retains the dead proxy.
    if ($null -eq $oldHttpProxy) { Remove-Item Env:HTTP_PROXY -ErrorAction SilentlyContinue } else { $env:HTTP_PROXY = $oldHttpProxy }
    if ($null -eq $oldHttpsProxy) { Remove-Item Env:HTTPS_PROXY -ErrorAction SilentlyContinue } else { $env:HTTPS_PROXY = $oldHttpsProxy }
    if ($null -eq $oldAllProxy) { Remove-Item Env:ALL_PROXY -ErrorAction SilentlyContinue } else { $env:ALL_PROXY = $oldAllProxy }
    if ($null -eq $oldNoProxy) { Remove-Item Env:NO_PROXY -ErrorAction SilentlyContinue } else { $env:NO_PROXY = $oldNoProxy }
    if ($null -eq $oldNoProxyLower) { Remove-Item Env:no_proxy -ErrorAction SilentlyContinue } else { $env:no_proxy = $oldNoProxyLower }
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

    # Hostile-env #3: Verify SymPy offline verification works through both FastAPI and
    # the Next.js loopback proxy (proving dead HTTP_PROXY & poisoned user-site were isolated),
    # and run a bundled-Python pure_math_sandbox subprocess under the Chinese+space path.
    Write-Host 'Verifying SymPy API under Chinese+space path, dead proxy, and poisoned user-site...'
    $eqPayload = '{"expr_a":"sin(x)**2 + cos(x)**2","expr_b":"1"}'
    $directEq = Invoke-WebRequest "$backend/api/lab/verify-equation" -Method Post -ContentType 'application/json' -Body $eqPayload -TimeoutSec 20 -UseBasicParsing
    $directEqJson = $directEq.Content | ConvertFrom-Json
    if ($directEq.StatusCode -ne 200 -or $directEqJson.equivalent -ne $true) {
        throw "Direct /api/lab/verify-equation failed under hostile env: $($directEq.Content)"
    }
    $proxiedEq = Invoke-WebRequest "$frontend/api/lab/verify-equation" -Method Post -ContentType 'application/json' -Body $eqPayload -TimeoutSec 20 -UseBasicParsing
    $proxiedEqJson = $proxiedEq.Content | ConvertFrom-Json
    if ($proxiedEq.StatusCode -ne 200 -or $proxiedEqJson.equivalent -ne $true) {
        throw "Frontend-proxied /api/lab/verify-equation failed under dead HTTP_PROXY: $($proxiedEq.Content)"
    }
    $runtimeSearchRoots = @(
        (Join-Path $install 'resources\runtime'),
        (Join-Path $userRoot 'runtimes')
    ) | Where-Object { Test-Path -LiteralPath $_ }
    $bundledPy = $runtimeSearchRoots | ForEach-Object {
        Get-ChildItem -Path $_ -Recurse -Filter 'python.exe' -ErrorAction SilentlyContinue
    } | Select-Object -First 1
    if (-not $bundledPy) {
        throw "Bundled python.exe not found under $(Join-Path $install 'resources\runtime') or $(Join-Path $userRoot 'runtimes')"
    }
    $runtimeDir = Split-Path -Parent (Split-Path -Parent $bundledPy.FullName)
    $srcDir = Join-Path $runtimeDir 'core'
    if (-not (Test-Path -LiteralPath $srcDir)) {
        throw "Bundled core source dir not found at $srcDir"
    }
    $oldPyPath = $env:PYTHONPATH
    $oldPyUtf8 = $env:PYTHONUTF8
    try {
        # Keep poisoned PYTHONUSERBASE / PYTHONSTARTUP in the outer env so
        # run_pure_math_python_async proves its own child-process isolation.
        $env:PYTHONPATH = $srcDir
        $env:PYTHONUTF8 = '1'
        $probeScript = Join-Path $root 'sandbox_smoke.py'
        @'
import asyncio
from deeptutor.core.pure_math_sandbox import run_pure_math_python_async

code = 'import sympy as sp\nx = sp.Symbol("x")\nprint(sp.integrate(x**2, (x, 0, 3)))'
result = asyncio.run(run_pure_math_python_async(code))
assert result.exit_code == 0 and "9" in result.stdout, result
print("PURE_MATH_OK")
'@ | Set-Content -LiteralPath $probeScript -Encoding UTF8
        $sandboxOut = & $bundledPy.FullName -s $probeScript 2>&1
        if ($LASTEXITCODE -ne 0 -or ($sandboxOut -join "`n") -notmatch 'PURE_MATH_OK') {
            throw "pure_math_sandbox failed under Chinese+space path: $($sandboxOut -join "`n")"
        }
    } finally {
        if ($null -eq $oldPyPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue } else { $env:PYTHONPATH = $oldPyPath }
        if ($null -eq $oldPyUtf8) { Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue } else { $env:PYTHONUTF8 = $oldPyUtf8 }
    }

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
    if (Test-Path -LiteralPath $pdfProgIdPath) { throw 'Uninstall left HKCU\Software\Classes\Lucern.PDF behind' }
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
    if ($null -eq $oldHttpProxy) { Remove-Item Env:HTTP_PROXY -ErrorAction SilentlyContinue } else { $env:HTTP_PROXY = $oldHttpProxy }
    if ($null -eq $oldHttpsProxy) { Remove-Item Env:HTTPS_PROXY -ErrorAction SilentlyContinue } else { $env:HTTPS_PROXY = $oldHttpsProxy }
    if ($null -eq $oldAllProxy) { Remove-Item Env:ALL_PROXY -ErrorAction SilentlyContinue } else { $env:ALL_PROXY = $oldAllProxy }
    if ($null -eq $oldNoProxy) { Remove-Item Env:NO_PROXY -ErrorAction SilentlyContinue } else { $env:NO_PROXY = $oldNoProxy }
    if ($null -eq $oldNoProxyLower) { Remove-Item Env:no_proxy -ErrorAction SilentlyContinue } else { $env:no_proxy = $oldNoProxyLower }
    if ($null -eq $oldPythonUserBase) { Remove-Item Env:PYTHONUSERBASE -ErrorAction SilentlyContinue } else { $env:PYTHONUSERBASE = $oldPythonUserBase }
    if ($null -eq $oldPythonStartup) { Remove-Item Env:PYTHONSTARTUP -ErrorAction SilentlyContinue } else { $env:PYTHONSTARTUP = $oldPythonStartup }
    if ($null -eq $oldVirtualEnv) { Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue } else { $env:VIRTUAL_ENV = $oldVirtualEnv }
    if ($null -eq $oldCondaPrefix) { Remove-Item Env:CONDA_PREFIX -ErrorAction SilentlyContinue } else { $env:CONDA_PREFIX = $oldCondaPrefix }
    if (Test-Path $log) { Copy-Item $log "$desktop/.local/windows-x64/installed-app.log" -Force }
}
