# Lucern · 澄灯 for MacOS and Windows

A double-clickable desktop app for Lucern · 澄灯. On first launch it installs its
bundled runtime, starts the Python and Node services on loopback, and opens
the complete Lucern web UI in its window. Users need no terminal, Python,
Node, npm, Git or source checkout.

This is a preview. Models and providers are configured in Lucern's normal
Settings; no credentials or user data ship with the app. Optional external
tools (Manim/LaTeX, partner CLIs, remote services) keep their usual
requirements.

## Editions

| Target        | Name                                  | Short                 | Downloads                                              |
| ------------- | ------------------------------------- | --------------------- | ------------------------------------------------------ |
| `macos-arm64` | Lucern for MacOS with Apple Silicon   | MacOS (Apple Silicon) | `Lucern-MacOS-Apple-Silicon-v<version>.dmg`            |
| `macos-x64`   | Lucern for MacOS with Intel Silicon   | MacOS (Intel)         | `Lucern-MacOS-Intel-v<version>.dmg`                    |
| `windows-x64` | Lucern for Windows                    | Windows               | `Lucern-Windows-v<version>-Setup.exe`, `…-Portable.zip` |

- The app version is the DeepTutor version it bundles, read from
  `deeptutor/__version__.py` via the sealed runtime, so `package.json` stays at
  `0.0.0`. The start screen and About show the full name with the version;
  the web UI's sidebar uses the short name, and Settings → About shows both.
  The web UI recognises the app by the `OpenDeepTutor/<version> (macOS; arm64)`
  user-agent marker (`(macOS; x64)`, `(Windows; x64)`); names live in
  `src/platform.mjs` and `web/lib/version.ts`.
- The shell (start screen, menus, dialogs) starts in English and then follows
  the interface language and theme chosen in DeepTutor's Settings
  (`data/user/settings/interface.json`), including live changes. Copy lives in
  `src/i18n.mjs` for every language the web UI ships.

## Layout

```
src/                  the shell, shared by every platform
  platform.mjs        every run-time difference between MacOS and Windows
scripts/              build-runtime, seal-runtime, smoke, package (all take --target)
  lib/                target loading, app staging, MacOS packaging
platforms/
  macos-arm64/        target.mjs (Python/Node builds) + package.mjs (DMG)
  macos-x64/          target.mjs + package.mjs (DMG)
  windows-x64/        target.mjs + package.mjs (zip) + setup-ui/LucernSetup.cs (Plan B WPF Setup.exe)
```

Every build file of a target goes to `.local/<target>/`; downloads go to `out/`.

## Components

- **Shell**: Electron window, native menus, downloads, runtime supervision.
- **Core bundle**: Python source and modules, the production Next.js standalone
  build, Python 3.12.13 and Node 22.23.4 for the target, built from a
  committed revision.
- **Protocol 1**: the shell only manages startup, readiness, shutdown and core
  artifacts. No business API or React components are copied into the shell.

|          | MacOS                                                  | Windows                                   |
| -------- | ------------------------------------------------------ | ----------------------------------------- |
| Data     | `~/Library/Application Support/Open DeepTutor/workspace/data` | `%LOCALAPPDATA%\Open DeepTutor\workspace\data` |
| Runtimes | `…/Open DeepTutor/runtimes/<runtime-id>`               | same, under `%LOCALAPPDATA%`              |
| Logs     | `…/Open DeepTutor/logs/runtime.log`                    | same, under `%LOCALAPPDATA%`              |
| Window   | the shell's own title bar under the traffic lights     | native title bar and menu bar             |
| Shutdown | SIGTERM to each service's process group, then SIGKILL  | `taskkill /T /F` on each service's tree   |

Quitting stops the services this app started. It does not stop a separately
running `deeptutor start`. Web content has no preload, Node integration or
desktop IPC privileges; only the private shell page owns the native bridge.

## Build

Prerequisites (developers only): Node/npm and `uv`. MacOS targets build on a
Mac (`macos-x64` also on Apple Silicon, through Rosetta); `windows-x64` builds
on Windows 10+ using the built-in .NET Framework 4.x WPF compiler (`csc.exe`).

```sh
cd apps/desktop
npm ci
npm run check && npm test
npm run build:runtime -- --target macos-arm64   # snapshots this checkout's committed HEAD
npm run smoke -- --target macos-arm64           # boots the bundled core with no developer tools on PATH
npm run package -- --target macos-arm64         # out/Open-DeepTutor-MacOS-Apple-Silicon-v<version>.dmg
```

`--target` defaults to the computer you build on. Every build step (npm, Next)
runs on the target's own Node, so native packages match the target
architecture. `build:runtime` uses `git archive HEAD`, so commit first;
uncommitted changes are not bundled. Set `DEEPTUTOR_SOURCE` to build another
checkout. `npm start` runs the shell against this computer's bundled core.
`npm run icon` regenerates `assets/icon.icns` and `assets/icon.ico` from
`assets/mark.png` (MacOS only).

## Signing

- **Core bundles** are signed with one Ed25519 key for every platform; the
  manifest binds platform and architecture, so a bundle only installs on the
  edition it was built for. The private key is `.local/signing-private.pem`
  (ignored) or the `OPEN_DEEPTUTOR_SIGNING_KEY` environment variable; only
  `assets/runtime-public.pem` ships. Sealing refuses a key that does not match
  the public key. Keep a secure backup: losing it means shipped apps can no
  longer accept core updates. `--new-key` deliberately starts a new identity.
- **The MacOS apps** are signed ad hoc by default. Set `APPLE_SIGNING_IDENTITY`
  to a Developer ID Application identity during both runtime building and app
  packaging. Native code in the bundled Python, Node and Web dependencies is
  signed with secure timestamps before the core archive is sealed; interpreter
  entitlements live in `assets/entitlements.runtime.mac.plist`. The outer app
  uses `assets/entitlements.mac.plist`. Then notarize the DMG with
  `node scripts/notarize.mjs`; only an Accepted result is stapled and validated.
- **The Windows app** is unsigned; SmartScreen asks for confirmation on first
  open until an Authenticode certificate is added.

## Releases

Starting with the release after v1.7.1, every release must include both macOS
architectures: Apple Silicon (`macos-arm64`) and Intel (`macos-x64`), alongside
the Windows installer and portable ZIP. The `verify-release` job requires all
three builds to succeed and checks that all four versioned downloads and their
unversioned aliases are uploaded and nonempty. A missing Intel DMG means the
desktop release is incomplete; fix and rerun the failed build before reporting
the release as complete.

`.github/workflows/desktop-release.yml` runs when a DeepTutor GitHub Release is
published. For each target it verifies the tag matches
`deeptutor/__version__.py`, builds and smoke-tests the runtime, packages the
app and attaches the downloads to the release. Signed builds read the runtime
key and Apple signing and notarization credentials from the protected
`desktop-release` environment after deployment approval.

Pull requests, pushes to `dev` and manual branch validations use disposable
runtime keys. To validate signing, dispatch the workflow on a version tag.
To attach downloads to an existing release, select that same tag as the
workflow ref and the tag input, and enable `publish`. The notarization
diagnostics workflow also runs manually on version tags. Windows Authenticode
signing is not configured by this workflow.

## Core updates

The shell never `git pull`s or mutates a running Python environment. **Core →
Install Core Update…** accepts a signed `runtime.json` beside its `.tar.gz`.
The app verifies the signature, SHA-256, platform, architecture and protocol,
installs into a new version directory, backs up the desktop workspace, then
starts the candidate. A failed or interrupted trial restores the previous
runtime and workspace. Backups are kept. Automatic update discovery is not
connected yet.

## Verification

`npm test` covers edition names, language resolution, config validation,
signature and platform rejection, process shutdown, cancellation and local
service behaviour; CI runs it on Linux and Windows. `npm run smoke` boots the
real bundled core in a fresh temporary workspace, checks backend, frontend and
API proxy, then verifies both ports close. It does not call a paid model or
test optional external renderers. Windows CI also runs
`platforms/windows-x64/smoke-installer.ps1`: it silently installs the app,
opens the actual Electron window with a fresh data path containing spaces and
Chinese characters, checks UI/API readiness and service shutdown on window
close, then verifies uninstall preserves learning data and unrelated files.
`OPEN_DEEPTUTOR_TEST_HOME` selects a disposable desktop home for UI checks.

### Windows process-cold startup acceptance

Use a packaged Windows x64 release with its signed seed, the matching desktop
source revision and the pinned Electron dependency installed in this project.
Create the disposable fixture on a volume with space for the extracted runtime.
The observer requires Python 3.11+, psutil and websockets 15+.

```powershell
node scripts/prepare-startup-benchmark.mjs --package D:/bench/package/Lucern-win32-x64 --fixture D:/bench/homes
python scripts/benchmark-startup.py --fixture D:/bench/homes --samples 1 --output D:/bench/first-launch --load-context "first session after fixture initialization"
python scripts/benchmark-startup.py --fixture D:/bench/homes --samples 20 --output D:/bench/formal --load-context "dedicated idle host"
node scripts/check-startup-metrics.mjs D:/bench/formal/bundled.jsonl D:/bench/formal/attached.jsonl
```

For a separate virgin installation, add `--first-install` when preparing a new
fixture and use `--samples 1 --timeout-seconds 300` for its first launch. The
bundled home starts empty. Current Windows downloads launch their pre-expanded
runtime in place. Older archived packages extract the signed core during that
launch. The fixture records this distinction and verifies the pinned signing key
and critical entry points. The attached target starts with its installed services
and a new Electron profile. When the bundle uses Electron as Node, the attached
launcher alone gets a copy of the fixture preparer's Node executable. Use the
`--attached-node <node.exe>` option to select the build's pinned version.
Save these one-off installation readings separately from the process-cold series.

The first session populates the ordinary installed-home caches. Keep its results
beside the formal series. Each subsequent sample creates fresh desktop, renderer,
frontend and backend processes, with Windows file caches retained. The first
process is the deployed portable executable for bundled and the managed Python
desktop launcher named by the generated Lucern shortcut for attached. The observer validates the generated .lnk and opens it through ShellExecuteExW on
a named private Windows desktop. The default starts a fresh Windows Shell STA for each open. Each sample keeps both the shell-dispatch clock
and the first product process clock. An already-running Explorer and physical
pointer input are outside this experiment. The observer measures from Windows process
creation to the application's actionable-page timestamp. It separately focuses
a hydrated control, sends the native close request, selects full quit, and
verifies that the window's process owns an HWND enumerated on that desktop,
and checks that the owned process tree exits. It records unsuccessful launches,
machine/load context, signed runtime identity and the nearest-rank P95 across
all 20 samples for each host. Acceptance requires splash ≤400 ms, backend
≤2500 ms, and both Electron-ready and process-start totals ≤4000 ms.
The first-frame timestamp also supplies process-to-first-frame and shortcut-to-first-frame timings. The separate shortcut-to-usable P95 includes Windows link dispatch. Retain its timing
and the full sample files when reporting an exceeded budget. Bundled samples
must also have a clean backend shutdown record from a process in the measured
Windows job, written during that launch. The attached host has its own stop
protocol. Both hosts must return to their original process count.

For an additional measurement with a resident shell session, run

```shell
python scripts/benchmark-startup.py --fixture D:/bench/homes --host attached --shell-session resident --samples 20 --output D:/bench/resident --load-context "dedicated idle host, resident shell STA"
```

The shell helper and its Windows console host stay in the private Job Object. Every
target, Electron browser, backend, server and renderer starts fresh, and the observer
requires all product processes to exit between runs. The first link opens in the new
shell session and counts toward the reported P95. Both shell modes invoke the real
shortcut through ShellExecuteExW.

Windows uses a single Chromium status window by default. If you opt in with
`DEEPTUTOR_WIN32_BRAND_SPLASH=1`, a transient native window reports a frame after
drawing the icon and confirming foreground pixels. The Chromium window then
owns progress and actions. The `splash_source` field identifies which window
produced the observed first frame. Benchmark the default configuration for releases.
