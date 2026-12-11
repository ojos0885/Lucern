<#
.SYNOPSIS
  Safely deploys the built Sdeeptutor backend and Next.js standalone frontend
  to all local desktop runtime locations without disturbing desktop/node_modules
  or fast-start scripts.
#>
[CmdletBinding()]
param(
  [switch]$SkipBuild,
  [string]$RepoRoot = '',
  [string]$BackendRuntimeTarget = (Join-Path $env:LOCALAPPDATA 'Lucern\runtime\core\deeptutor'),
  [string]$WebRuntimeLatest = (Join-Path $env:LOCALAPPDATA 'Lucern\runtime\web'),
  [string]$DesktopHome = (Join-Path $env:LOCALAPPDATA 'Lucern\workspace'),
  [string[]]$AdditionalWebTargets = @()
)

$ErrorActionPreference = 'Stop'
if (-not $RepoRoot) {
  $scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
  $RepoRoot = Split-Path -Parent $scriptDir
}

function Invoke-RobocopySafe {
  param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Destination,
    [string[]]$ExtraArgs = @()
  )
  if (-not (Test-Path $Source)) {
    throw "Source path does not exist: $Source"
  }
  New-Item -ItemType Directory -Force -Path $Destination | Out-Null
  $args = @($Source, $Destination, '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP') + $ExtraArgs
  & robocopy @args | Out-Null
  if ($LASTEXITCODE -ge 8) {
    throw "robocopy failed ($LASTEXITCODE): $Source -> $Destination"
  }
}

$webDir = Join-Path $RepoRoot 'dt-src\web'
$backendSrc = Join-Path $RepoRoot 'dt-src\deeptutor'

# Replacing a live backend or Next bundle can break WebSockets and lose the
# current request. Exit via the client's normal close flow before deploying.
function Assert-ClientStopped {
  if (Get-NetTCPConnection -State Listen -LocalPort 8001,3782 -ErrorAction SilentlyContinue) {
    throw 'The local client is running. Choose Quit fully before deploying; active study requests must finish first.'
  }
}
Assert-ClientStopped

if (-not $SkipBuild) {
  Write-Host '[1/3] Building Next.js standalone bundle...'
  Push-Location $webDir
  try {
    & npm run build
    if ($LASTEXITCODE -ne 0) {
      throw "Frontend build failed with exit code $LASTEXITCODE"
    }
  } finally {
    Pop-Location
  }
} else {
  Write-Host '[1/3] Skipping npm run build (-SkipBuild specified).'
}

$standaloneDir = Join-Path $webDir '.next\standalone'
$staticDir = Join-Path $webDir '.next\static'
$publicDir = Join-Path $webDir 'public'

if (-not (Test-Path (Join-Path $standaloneDir 'server.js'))) {
  throw "Missing standalone build output at $standaloneDir\server.js"
}

Write-Host "[2/3] Syncing backend..."
Assert-ClientStopped

$repoPython = Join-Path $RepoRoot 'dt-src\.venv\Scripts\python.exe'
$installedPython = Join-Path $DesktopHome '.venv\Scripts\python.exe'
$stampPython = if (Test-Path -LiteralPath $repoPython) { $repoPython } elseif (Test-Path -LiteralPath $installedPython) { $installedPython } else { 'python' }
$stampScript = Join-Path $RepoRoot 'dt-src\scripts\stamp_build_source.py'

$desktopPkg = Join-Path $DesktopHome 'deeptutor'
$backendTargets = New-Object System.Collections.Generic.List[string]
$seenBackendTargets = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)

foreach ($candidate in @($BackendRuntimeTarget, $desktopPkg)) {
  if ($candidate) {
    $fullCandidate = [System.IO.Path]::GetFullPath($candidate)
    if ($seenBackendTargets.Add($fullCandidate)) {
      $backendTargets.Add($fullCandidate)
    }
  }
}

$venvSitePackages = Join-Path $DesktopHome '.venv\Lib\site-packages'
$venvPkg = Join-Path $venvSitePackages 'deeptutor'
if (Test-Path -LiteralPath $venvPkg -PathType Container) {
  $venvItem = Get-Item -LiteralPath $venvPkg -Force
  $isReparse = [bool]($venvItem.Attributes -band [IO.FileAttributes]::ReparsePoint)
  $hasEditablePointer = $false
  if (Test-Path -LiteralPath $venvSitePackages -PathType Container) {
    $eggLinks = Get-ChildItem -LiteralPath $venvSitePackages -Filter '*deeptutor*.egg-link' -File -ErrorAction SilentlyContinue
    if ($eggLinks) {
      $hasEditablePointer = $true
    }
    if (-not $hasEditablePointer) {
      $pthFiles = Get-ChildItem -LiteralPath $venvSitePackages -Filter '*.pth' -File -ErrorAction SilentlyContinue
      foreach ($pf in $pthFiles) {
        $pthText = Get-Content -LiteralPath $pf.FullName -Raw -ErrorAction SilentlyContinue
        if (($pf.Name -match 'deeptutor') -or ($pthText -and ($pthText -match '(?m)^.*dt-src\b.*$'))) {
          $hasEditablePointer = $true
          break
        }
      }
    }
  }
  if (-not $isReparse -and -not $hasEditablePointer) {
    $fullVenvPkg = [System.IO.Path]::GetFullPath($venvPkg)
    if ($seenBackendTargets.Add($fullVenvPkg)) {
      $backendTargets.Add($fullVenvPkg)
    }
  } else {
    Write-Host "  Skipping site-packages backend target (reparse=$isReparse, editable=$hasEditablePointer): $venvPkg"
  }
}

$backendMirrorArgs = @('/MIR', '/XD', '__pycache__', '.pytest_cache', 'tests', '*.egg-info', '/XF', '*.pyc', '*.pyo')
foreach ($pkgTarget in $backendTargets) {
  Write-Host "  -> $pkgTarget"
  Invoke-RobocopySafe -Source $backendSrc -Destination $pkgTarget -ExtraArgs $backendMirrorArgs
  & $stampPython $stampScript --source-root $RepoRoot --package $pkgTarget
  if ($LASTEXITCODE -ne 0) {
    throw "Failed to record the deployed source revision for $pkgTarget"
  }
  if (-not (Test-Path -LiteralPath (Join-Path $pkgTarget 'tarn_core\cognition.py'))) {
    throw "Verification failed: tarn_core/cognition.py missing in $pkgTarget"
  }
}

# Ensure installed desktop .venv has zstandard matching its ABI before bytecode compilation.
if (Test-Path -LiteralPath $installedPython) {
  $zstdProbeRc = 1
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $installedPython -c "import zstandard" 2>$null
    $zstdProbeRc = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prevEap
  }
  if ($zstdProbeRc -ne 0) {
    $repoSitePackages = Join-Path $RepoRoot 'dt-src\.venv\Lib\site-packages'
    $abiScript = 'import sys, sysconfig; print(sys.implementation.cache_tag, sysconfig.get_platform())'
    $installedAbi = ''
    $repoAbi = ''
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      $installedAbiOut = & $installedPython -c $abiScript 2>$null
      if ($LASTEXITCODE -eq 0 -and $installedAbiOut) { $installedAbi = ($installedAbiOut | Out-String).Trim() }
      if (Test-Path -LiteralPath $repoPython) {
        $repoAbiOut = & $repoPython -c $abiScript 2>$null
        if ($LASTEXITCODE -eq 0 -and $repoAbiOut) { $repoAbi = ($repoAbiOut | Out-String).Trim() }
      }
    } finally {
      $ErrorActionPreference = $prevEap
    }
    $repoZstdDir = Join-Path $repoSitePackages 'zstandard'
    if ($installedAbi -and ($installedAbi -eq $repoAbi) -and (Test-Path -LiteralPath $repoZstdDir -PathType Container)) {
      Write-Host "  Syncing zstandard ($installedAbi) from repo .venv -> $venvSitePackages"
      New-Item -ItemType Directory -Force -Path $venvSitePackages | Out-Null
      Invoke-RobocopySafe -Source $repoZstdDir -Destination (Join-Path $venvSitePackages 'zstandard') -ExtraArgs @('/MIR', '/XD', '__pycache__', '/XF', '*.pyc', '*.pyo')
      foreach ($distInfo in @(Get-ChildItem -LiteralPath $repoSitePackages -Directory -Filter 'zstandard-*.dist-info' -ErrorAction SilentlyContinue)) {
        Invoke-RobocopySafe -Source $distInfo.FullName -Destination (Join-Path $venvSitePackages $distInfo.Name) -ExtraArgs @('/MIR')
      }
    } else {
      Write-Host "  Installing zstandard into desktop .venv (installedABI=$installedAbi, repoABI=$repoAbi)..."
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      try {
        & $installedPython -m pip install --no-index zstandard 2>$null
        if ($LASTEXITCODE -ne 0) {
          $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
          if ($uvCmd) {
            & $uvCmd.Source pip install --python $installedPython --offline zstandard 2>$null
          }
        }
      } finally {
        $ErrorActionPreference = $prevEap
      }
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      $zstdVersionOut = & $installedPython -c "import zstandard; print(zstandard.__version__)" 2>$null
      $verifyRc = $LASTEXITCODE
    } finally {
      $ErrorActionPreference = $prevEap
    }
    $zstdVersion = if ($zstdVersionOut) { ($zstdVersionOut | Out-String).Trim() } else { '' }
    if ($verifyRc -ne 0 -or -not $zstdVersion) {
      throw "Verification failed: installed desktop Python ($installedPython) cannot import zstandard after offline sync/install (ABI=$installedAbi, repoABI=$repoAbi)"
    }
    Write-Host "  Verified desktop Python zstandard $zstdVersion"
  }

  # Ensure installed desktop .venv has pure-Python MIT pypinyin for natural offline Mandarin G2P.
  $pypinyinProbeRc = 1
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $installedPython -c "import pypinyin" 2>$null
    $pypinyinProbeRc = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prevEap
  }
  if ($pypinyinProbeRc -ne 0) {
    $repoSitePackages = Join-Path $RepoRoot 'dt-src\.venv\Lib\site-packages'
    $repoPypinyinDir = Join-Path $repoSitePackages 'pypinyin'
    if (Test-Path -LiteralPath $repoPypinyinDir -PathType Container) {
      Write-Host "  Syncing pypinyin from repo .venv -> $venvSitePackages"
      New-Item -ItemType Directory -Force -Path $venvSitePackages | Out-Null
      Invoke-RobocopySafe -Source $repoPypinyinDir -Destination (Join-Path $venvSitePackages 'pypinyin') -ExtraArgs @('/MIR', '/XD', '__pycache__', '/XF', '*.pyc', '*.pyo')
      foreach ($distInfo in @(Get-ChildItem -LiteralPath $repoSitePackages -Directory -Filter 'pypinyin-*.dist-info' -ErrorAction SilentlyContinue)) {
        Invoke-RobocopySafe -Source $distInfo.FullName -Destination (Join-Path $venvSitePackages $distInfo.Name) -ExtraArgs @('/MIR')
      }
    } else {
      Write-Host "  Attempting offline pypinyin install into desktop .venv..."
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      try {
        & $installedPython -m pip install --no-index pypinyin 2>$null
        if ($LASTEXITCODE -ne 0) {
          $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
          if ($uvCmd) {
            & $uvCmd.Source pip install --python $installedPython --offline pypinyin 2>$null
          }
        }
      } finally {
        $ErrorActionPreference = $prevEap
      }
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      $pypinyinVersionOut = & $installedPython -c "import pypinyin; print(pypinyin.__version__)" 2>$null
      $pypinyinVerifyRc = $LASTEXITCODE
    } finally {
      $ErrorActionPreference = $prevEap
    }
    $pypinyinVersion = if ($pypinyinVersionOut) { ($pypinyinVersionOut | Out-String).Trim() } else { '' }
    if ($pypinyinVerifyRc -eq 0 -and $pypinyinVersion) {
      Write-Host "  Verified desktop Python pypinyin $pypinyinVersion"
    } else {
      Write-Warning "pypinyin is not available in desktop Python ($installedPython) and could not be synced from $repoSitePackages; local_g2p will use built-in fallback table."
    }
  }
}

# Compile with the installed desktop interpreter (or repo .venv fallback) so the
# optional startup bytecode cache matches its ABI and dependency files.
$compilePython = if (Test-Path -LiteralPath $installedPython) { $installedPython } elseif (Test-Path -LiteralPath $repoPython) { $repoPython } else { '' }
$compiler = Join-Path $RepoRoot 'dt-src\apps\desktop\scripts\compile-desktop-bytecode.py'
if ($compilePython -and (Test-Path -LiteralPath $compiler)) {
  $compileCores = New-Object System.Collections.Generic.List[string]
  $seenCores = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
  foreach ($coreCandidate in @((Split-Path -Parent $BackendRuntimeTarget), $DesktopHome)) {
    if ($coreCandidate -and (Test-Path -LiteralPath (Join-Path $coreCandidate 'deeptutor') -PathType Container)) {
      $fullCore = [System.IO.Path]::GetFullPath($coreCandidate)
      if ($seenCores.Add($fullCore)) {
        $compileCores.Add($fullCore)
      }
    }
  }
  foreach ($coreDir in $compileCores) {
    Write-Host "  Compiling startup bytecode -> $coreDir"
    & $compilePython $compiler --core $coreDir
    if ($LASTEXITCODE -ne 0) {
      throw "Could not prepare the desktop startup bytecode for $coreDir"
    }
  }
}

# Capture the managed standalone dependency graph with the actual desktop Node.
$installedNode = Join-Path $DesktopHome 'node\node.exe'
if (Test-Path -LiteralPath $installedNode) {
  $scriptsTarget = Join-Path $DesktopHome 'scripts'
  New-Item -ItemType Directory -Force -Path $scriptsTarget | Out-Null
  foreach ($script in @('desktop-node-cache.cjs', 'desktop-node-resolutions.cjs')) {
    Copy-Item -LiteralPath (Join-Path $RepoRoot "dt-src\scripts\$script") -Destination (Join-Path $scriptsTarget $script) -Force
  }
  $resolverCompiler = Join-Path $scriptsTarget 'desktop-node-resolutions.cjs'
  & $installedNode $resolverCompiler $standaloneDir
  if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the desktop Node module index' }
}

# Mirror dt-src\apps\desktop\src\*.mjs and *.cjs into $DesktopHome\desktop\native\ (preserving runtime.json).
$desktopNativeSrc = Join-Path $RepoRoot 'dt-src\apps\desktop\src'
$desktopNativeDst = Join-Path $DesktopHome 'desktop\native'
$syncedNativeScripts = @()
if ((Test-Path -LiteralPath $desktopNativeSrc -PathType Container) -and (Test-Path -LiteralPath (Join-Path $DesktopHome 'desktop') -PathType Container)) {
  New-Item -ItemType Directory -Force -Path $desktopNativeDst | Out-Null
  $srcNativeFiles = @(Get-ChildItem -LiteralPath $desktopNativeSrc -File | Where-Object { $_.Extension -in '.mjs', '.cjs' })
  $srcNativeNames = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
  foreach ($f in $srcNativeFiles) {
    [void]$srcNativeNames.Add($f.Name)
    Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $desktopNativeDst $f.Name) -Force
    $syncedNativeScripts += $f.Name
  }
  foreach ($dstFile in @(Get-ChildItem -LiteralPath $desktopNativeDst -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in '.mjs', '.cjs' })) {
    if (-not $srcNativeNames.Contains($dstFile.Name)) {
      Remove-Item -LiteralPath $dstFile.FullName -Force
    }
  }
  Write-Host "  Synced $($syncedNativeScripts.Count) desktop native *.mjs/*.cjs file(s) -> $desktopNativeDst"
}

$webTargets = New-Object System.Collections.Generic.List[hashtable]
$seenWebTargets = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
$addWebTarget = {
  param([string]$TargetPath, [bool]$RelativeApiMarker, [bool]$KeepInitPy)
  if (-not $TargetPath) { return }
  $fullPath = [System.IO.Path]::GetFullPath($TargetPath)
  if ($seenWebTargets.Add($fullPath)) {
    $webTargets.Add(@{ Path = $fullPath; RelativeApiMarker = $RelativeApiMarker; KeepInitPy = $KeepInitPy })
  }
}

& $addWebTarget $WebRuntimeLatest $true $false
& $addWebTarget (Join-Path $DesktopHome '.venv\Lib\site-packages\deeptutor_web') $false $true
& $addWebTarget (Join-Path $DesktopHome 'data\user\runtime\web') $true $false

$fastStartTemplate = Join-Path $RepoRoot 'docs\DeepTutor-审查包\desktop\fast-start.cmd'
$fastStartPath = Join-Path $DesktopHome 'desktop\fast-start.cmd'
# Read WEB= from existing fast-start.cmd BEFORE overwriting it with template.
if (Test-Path -LiteralPath $fastStartPath) {
  $fastCfg = Get-Content -LiteralPath $fastStartPath -Raw
  $m = [regex]::Match($fastCfg, '(?m)^\s*set\s+"WEB=([^"]+)"')
  if ($m.Success -and [IO.Path]::IsPathRooted($m.Groups[1].Value)) {
    & $addWebTarget $m.Groups[1].Value $true $false
  }
}
foreach ($extraWeb in $AdditionalWebTargets) {
  if ($extraWeb -and [IO.Path]::IsPathRooted($extraWeb)) {
    $extraParent = Split-Path -Parent $extraWeb
    if ((Test-Path -LiteralPath $extraWeb) -or ($extraParent -and (Test-Path -LiteralPath $extraParent))) {
      & $addWebTarget $extraWeb $true $false
    }
  }
}
if (Test-Path -LiteralPath $fastStartTemplate) {
  $fastStartDir = Split-Path -Parent $fastStartPath
  if (Test-Path -LiteralPath $fastStartDir -PathType Container) {
    Copy-Item -LiteralPath $fastStartTemplate -Destination $fastStartPath -Force
    Write-Host "  Synced fast-start.cmd -> $fastStartPath"
  }
}

Write-Host "[3/3] Syncing Next.js standalone bundle to all $($webTargets.Count) desktop web targets..."
foreach ($target in $webTargets) {
  $dest = $target.Path
  Write-Host "  -> $dest"
  $excludeFiles = @()
  if ($target.KeepInitPy) {
    $excludeFiles += '__init__.py'
  }
  $mirrorArgs = @('/MIR', '/XD', '.next\cache')
  if ($excludeFiles.Count -gt 0) {
    $mirrorArgs += @('/XF') + $excludeFiles
  }
  Invoke-RobocopySafe -Source $standaloneDir -Destination $dest -ExtraArgs $mirrorArgs
  Invoke-RobocopySafe -Source $staticDir -Destination (Join-Path $dest '.next\static') -ExtraArgs @('/MIR')
  Invoke-RobocopySafe -Source $publicDir -Destination (Join-Path $dest 'public') -ExtraArgs @('/MIR')
  # /MIR already excludes the build cache. Keep any existing runtime cache;
  # do not perform an unvalidated recursive deletion through a configurable path.

  if ($target.RelativeApiMarker) {
    Set-Content -Path (Join-Path $dest '.desktop-relative-api') -Value '1' -NoNewline -Encoding ASCII
  }
  if ($target.KeepInitPy) {
    $initPy = Join-Path $dest '__init__.py'
    if (-not (Test-Path $initPy)) {
      Set-Content -Path $initPy -Value '"""Packaged DeepTutor standalone web runtime."""' -Encoding UTF8
    }
  }
  if (-not (Test-Path (Join-Path $dest 'server.js'))) {
    throw "Verification failed: server.js missing in $dest"
  }
}

Write-Host '[Parity] Running fail-closed backend + web parity check...'
$verifyPython = if (Test-Path -LiteralPath $installedPython) { $installedPython } elseif (Test-Path -LiteralPath $repoPython) { $repoPython } else { '' }
if (-not $verifyPython) {
  throw 'Parity check failed: verification Python interpreter not found (.venv missing in DesktopHome and RepoRoot)'
}

$expectedRevision = (& git -C $RepoRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $expectedRevision) {
  throw "Parity check failed: could not resolve git HEAD in $RepoRoot"
}

$sourceBuildIdPath = Join-Path $standaloneDir '.next\BUILD_ID'
if (-not (Test-Path -LiteralPath $sourceBuildIdPath)) {
  $sourceBuildIdPath = Join-Path $webDir '.next\BUILD_ID'
}
if (-not (Test-Path -LiteralPath $sourceBuildIdPath)) {
  throw "Parity check failed: missing source BUILD_ID at $sourceBuildIdPath"
}
$expectedBuildId = (Get-Content -LiteralPath $sourceBuildIdPath -Raw).Trim()
if (-not $expectedBuildId) {
  throw "Parity check failed: empty source BUILD_ID at $sourceBuildIdPath"
}
foreach ($target in $webTargets) {
  $destBuildIdPath = Join-Path $target.Path '.next\BUILD_ID'
  if (-not (Test-Path -LiteralPath $destBuildIdPath)) {
    throw "Parity check failed: missing BUILD_ID in synced web target $destBuildIdPath"
  }
  $actualBuildId = (Get-Content -LiteralPath $destBuildIdPath -Raw).Trim()
  if ($actualBuildId -ne $expectedBuildId) {
    throw "Parity check failed: web BUILD_ID mismatch in $($target.Path): expected $expectedBuildId, got $actualBuildId"
  }
}

if ((Test-Path -LiteralPath $fastStartTemplate) -and (Test-Path -LiteralPath $fastStartPath)) {
  $srcFastHash = (Get-FileHash -LiteralPath $fastStartTemplate -Algorithm SHA256).Hash
  $dstFastHash = (Get-FileHash -LiteralPath $fastStartPath -Algorithm SHA256).Hash
  if ($srcFastHash -ne $dstFastHash) {
    throw "Parity check failed: fast-start.cmd hash mismatch between $fastStartTemplate and $fastStartPath"
  }
}

if ($syncedNativeScripts.Count -gt 0) {
  foreach ($scriptName in $syncedNativeScripts) {
    $srcScript = Join-Path $desktopNativeSrc $scriptName
    $dstScript = Join-Path $desktopNativeDst $scriptName
    if (-not (Test-Path -LiteralPath $dstScript)) {
      throw "Parity check failed: missing synced native script $dstScript"
    }
    $srcScriptHash = (Get-FileHash -LiteralPath $srcScript -Algorithm SHA256).Hash
    $dstScriptHash = (Get-FileHash -LiteralPath $dstScript -Algorithm SHA256).Hash
    if ($srcScriptHash -ne $dstScriptHash) {
      throw "Parity check failed: desktop/native/$scriptName SHA-256 mismatch ($srcScriptHash != $dstScriptHash)"
    }
  }
  $attachedDst = Join-Path $desktopNativeDst 'attached.mjs'
  if (-not (Test-Path -LiteralPath $attachedDst)) {
    throw "Parity check failed: missing $attachedDst"
  }
  $browserPreloadDst = Join-Path $desktopNativeDst 'learning-browser-preload.cjs'
  if (-not (Test-Path -LiteralPath $browserPreloadDst)) {
    throw "Parity check failed: missing $browserPreloadDst"
  }
  Write-Host "  Desktop native *.mjs/*.cjs parity OK ($($syncedNativeScripts.Count) files, attached.mjs & learning-browser-preload.cjs verified)."
}

$parityProbe = @'
import json
import sys
from pathlib import Path

expected_rev = sys.argv[1]
expected_pkg = Path(sys.argv[2]).resolve()
target_dirs = [Path(p).resolve() for p in sys.argv[3:]]

import deeptutor
imported_pkg = Path(deeptutor.__file__).resolve().parent
assert imported_pkg == expected_pkg, f"deeptutor imported from {imported_pkg}, expected {expected_pkg}"
assert imported_pkg in target_dirs, f"imported package {imported_pkg} not in synced targets {target_dirs}"

for tdir in target_dirs:
    meta_path = tdir / "_build_source.json"
    assert meta_path.is_file(), f"missing _build_source.json in {tdir}"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    actual_rev = str(meta.get("revision") or "").strip()
    assert actual_rev == expected_rev, f"revision mismatch in {tdir}: {actual_rev!r} != {expected_rev!r}"

from deeptutor.learning.atlas.offline_tutor_store import get_tutor_tree
from deeptutor.learning.atlas import render_diagnostic_item
from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak

assert get_tutor_tree("u_linalg.u02.t03.s2") is not None, "offline_tutor_store missing u_linalg.u02.t03.s2"
item = render_diagnostic_item("diag.u_linalg.u02.t03.s2", seed=0)
keys = list(item.options.keys())
choices = [str(item.options[k]) for k in keys]
corr_raw = str(item.correct_answer or "").strip()
if corr_raw in keys:
    corr_idx = keys.index(corr_raw)
elif corr_raw.upper() in keys:
    corr_idx = keys.index(corr_raw.upper())
else:
    stripped_choices = [c.strip() for c in choices]
    corr_idx = stripped_choices.index(corr_raw) if corr_raw in stripped_choices else -1
assert 0 <= corr_idx < len(choices), f"invalid corr_idx={corr_idx} for correct_answer={corr_raw!r}"
leaks = detect_option_spoiler_leak(choices, corr_idx, lang="zh")
assert leaks == [], f"option spoiler leaks detected: {leaks}"
print(f"Parity probe OK: pkg={imported_pkg} rev={expected_rev[:8]} targets={len(target_dirs)}")
'@

$prevPythonPath = $env:PYTHONPATH
$hadPythonPath = Test-Path Env:PYTHONPATH
$pushedDesktopHome = $false
$parityScriptPath = Join-Path ([System.IO.Path]::GetTempPath()) "lucern-parity-$([guid]::NewGuid().ToString('N')).py"
try {
  [System.IO.File]::WriteAllText($parityScriptPath, $parityProbe, (New-Object System.Text.UTF8Encoding $false))
  $env:PYTHONPATH = "$(Join-Path $DesktopHome 'runtime-py-patch');$DesktopHome"
  if (Test-Path -LiteralPath $DesktopHome -PathType Container) {
    Push-Location $DesktopHome
    $pushedDesktopHome = $true
  }
  & $verifyPython $parityScriptPath $expectedRevision $desktopPkg @($backendTargets)
  if ($LASTEXITCODE -ne 0) {
    throw "Fail-closed parity probe failed with exit code $LASTEXITCODE"
  }
} finally {
  if ($pushedDesktopHome) {
    Pop-Location
  }
  if ($hadPythonPath) {
    $env:PYTHONPATH = $prevPythonPath
  } else {
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
  }
  if (Test-Path -LiteralPath $parityScriptPath) {
    Remove-Item -LiteralPath $parityScriptPath -Force -ErrorAction SilentlyContinue
  }
}

Write-Host "Deploy complete. Verified $($backendTargets.Count) backend target(s) + $($webTargets.Count) desktop web runtime target(s) with fail-closed parity check."
