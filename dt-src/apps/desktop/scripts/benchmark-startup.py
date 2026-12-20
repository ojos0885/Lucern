"""Measure process-cold Windows desktop launches in disposable, pre-initialized homes."""

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import platform
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
import winreg

import psutil
from websockets.sync.client import connect

_native_spec = importlib.util.spec_from_file_location(
    "startup_process", Path(__file__).with_name("windows-startup-process.py")
)
_native = importlib.util.module_from_spec(_native_spec)
_native_spec.loader.exec_module(_native)

GUI = ctypes.WinDLL("user32", use_last_error=True)
WINDOW_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
GUI.CreateDesktopW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
GUI.CreateDesktopW.restype = wintypes.HANDLE
GUI.CloseDesktop.argtypes = [wintypes.HANDLE]
GUI.EnumDesktopWindows.argtypes = [wintypes.HANDLE, WINDOW_CALLBACK, wintypes.LPARAM]
GUI.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
GUI.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
GUI.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
GUI.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
LOCAL_HTTP = build_opener(ProxyHandler({}))
ACTION_PROOF = """(() => {
 const controls = document.querySelectorAll([
   '[data-testid="onboarding-try-sample-btn"]',
   '[data-testid="wizard-tab-apikey"]',
   '[data-testid="wizard-skip-to-app-btn"]',
   'textarea', 'input[type="password"]', '[contenteditable="true"]',
   '[data-app-ready="true"] nav a[href]', '.dt-app-main main button', '.dt-app-main main a[href]'
 ].join(','));
 const c = [...controls].find(e => {
   const style = getComputedStyle(e);
   if (style.visibility !== 'visible' || style.opacity === '0') return false;
   const r = e.getBoundingClientRect();
   const x = (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2;
   const y = (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
   const hit = document.elementFromPoint(x, y);
   return hit && e.contains(hit) && r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < innerHeight &&
     r.left < innerWidth && !e.disabled && !e.readOnly && !e.closest('[inert],[aria-hidden="true"]');
 });
 if (!c) return {type: 'missing'};
 c.focus({preventScroll: true});
 return {type: c.dataset.testid || c.localName, path: location.pathname, focused: document.activeElement === c,
   hydrated: Object.keys(c).some(k => k.startsWith('__reactFiber$'))};
})()"""


def available_ports():
    # Stay outside the default Windows ephemeral client range used by Chromium
    # during startup; hold every selected port until the complete group exists.
    sockets = []
    try:
        for _ in range(128):
            sock = socket.socket()
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind(("127.0.0.1", 24000 + secrets.randbelow(16000)))
            except OSError:
                sock.close()
                continue
            sockets.append(sock)
            if len(sockets) == 5:
                return [str(bound.getsockname()[1]) for bound in sockets]
        raise RuntimeError("Could not allocate five free isolated loopback ports")
    finally:
        for sock in sockets:
            sock.close()


def job_members(job):
    # JOBOBJECT_BASIC_PROCESS_ID_LIST contains only processes inside this run.
    capacity = 64
    while True:

        class ProcessIds(ctypes.Structure):
            _fields_ = [
                ("assigned", wintypes.DWORD),
                ("count", wintypes.DWORD),
                ("ids", ctypes.c_size_t * capacity),
            ]

        ids = ProcessIds()
        if job.kernel.QueryInformationJobObject(
            job.handle, 3, ctypes.byref(ids), ctypes.sizeof(ids), None
        ):
            return ids.ids[: ids.count]
        error = ctypes.get_last_error()
        if error != 234:  # ERROR_MORE_DATA
            raise ctypes.WinError(error)
        capacity = max(capacity * 2, ids.assigned)


def browser_process(job, executable):
    for pid in job_members(job):
        try:
            process = psutil.Process(pid)
            if Path(process.exe()).samefile(executable) and not any(
                x.startswith("--type=") for x in process.cmdline()
            ):
                return process
        except psutil.NoSuchProcess:
            continue
    raise RuntimeError("No owned Electron browser process is running")


def pages(port):
    with LOCAL_HTTP.open(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
        return json.load(response)


def evaluate(page, expression, port):
    url = page["webSocketDebuggerUrl"]
    parts = urlsplit(url)
    if parts.scheme != "ws" or parts.hostname != "127.0.0.1" or parts.port != int(port):
        raise ValueError("DevTools debugger endpoint changed origin")
    with connect(url, open_timeout=2, close_timeout=0.3, proxy=None) as ws:
        ws.send(
            json.dumps(
                {
                    "id": 1,
                    "method": "Runtime.evaluate",
                    "params": {"expression": expression, "returnByValue": True},
                }
            )
        )
        while True:
            result = json.loads(ws.recv(timeout=3))
            if result.get("id") == 1:
                return result["result"]["result"].get("value")


def verify_and_quit(browser, port, row, desktop_handle):
    targets = pages(port)
    study = next(
        (
            p
            for p in targets
            if urlsplit(p["url"]).hostname == "127.0.0.1"
            and urlsplit(p["url"]).path in {"/chat", "/login", "/welcome"}
        ),
        None,
    )
    if study is None:
        raise RuntimeError("Learning page was not open")
    row["action"] = evaluate(study, ACTION_PROOF, port)
    windows = []

    @WINDOW_CALLBACK
    def receive_window(hwnd, _):
        owner = wintypes.DWORD()
        GUI.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value != browser.pid:
            return True
        name = ctypes.create_unicode_buffer(128)
        GUI.GetClassNameW(hwnd, name, len(name))
        if name.value.startswith("Chrome_WidgetWin_"):
            rect = wintypes.RECT()
            GUI.GetWindowRect(hwnd, ctypes.byref(rect))
            windows.append(((rect.right - rect.left) * (rect.bottom - rect.top), hwnd))
        return True

    if not GUI.EnumDesktopWindows(desktop_handle, receive_window, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if not windows:
        raise RuntimeError("No owned Electron window on the private Windows desktop")
    hwnd = max(windows)[1]
    # This HWND was enumerated only on the private desktop and its PID matched this job.
    row["private_desktop_verified"] = True
    if not GUI.PostMessageW(hwnd, 0x0010, 0, 0):  # WM_CLOSE
        raise ctypes.WinError(ctypes.get_last_error())
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        panel = next(
            (
                p
                for p in pages(port)
                if urlsplit(p["url"]).scheme == "file"
                and urlsplit(p["url"]).path.endswith("/close-panel.html")
            ),
            None,
        )
        if panel and evaluate(panel, "Boolean(document.getElementById('quit'))", port):
            evaluate(
                panel,
                "setTimeout(()=>document.getElementById('quit').click(),20);true",
                port,
            )
            break
        time.sleep(0.04)
    else:
        raise TimeoutError("Native quit panel did not open")
    row["graceful_exit"] = browser.wait(timeout=20) == 0


def read_new_metric(log, offset):
    if log.is_file() and log.stat().st_size > offset:
        with log.open("rb") as stream:
            stream.seek(offset)
            line = stream.readline()
        if line.endswith(b"\n"):
            return json.loads(line)
    return None


def read_attached_shortcut(config, root):
    # Check that ShellExecuteEx will open only the native target in this fixture.
    lnk = Path(config["shortcut"]).resolve(strict=True)
    if not lnk.is_relative_to(root):
        raise ValueError("Shortcut must belong to the fixture")
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LUCERN_BENCH_LINK);"
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
        "@{target=$s.TargetPath;args=$s.Arguments;cwd=$s.WorkingDirectory}|ConvertTo-Json -Compress"
    )
    data = json.loads(
        subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, "LUCERN_BENCH_LINK": str(lnk)},
            encoding="utf8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    )
    desktop = root / "attached/desktop"
    target = root / "attached/.venv/Scripts/pythonw.exe"
    if Path(data["target"]) != target or Path(data["cwd"]) != desktop:
        raise ValueError("Shortcut does not point to the fixture's native desktop")
    expected = '-E -s -S -B -X utf8 "' + str(desktop / "desktop_launch.py") + '"'
    if data["args"] != expected:
        raise ValueError("Unexpected installed desktop launcher arguments")
    return [str(target), "-E", "-s", "-S", "-B", "-X", "utf8", str(desktop / "desktop_launch.py")]


class ResidentShell:
    """Keep only the shell helper between samples. All product processes must exit."""

    def __init__(self, jobs):
        self.jobs = jobs
        self.job = self.process = self.directory = None

    def launch(self, env, home, desktop, config, receipt):
        if self.process is None:
            self.job = self.jobs.WindowsJob.desktop_lifetime()
            self.directory = tempfile.TemporaryDirectory(dir=home, prefix="resident-shell-")
            root = Path(self.directory.name)
            self.process = _native.DesktopProcess(
                [
                    config["python"],
                    "-I",
                    "-S",
                    str(Path(__file__).with_name("windows-startup-process.py")),
                    "--resident",
                    config["shortcut"],
                    str(root),
                ],
                cwd=home / "desktop",
                env=env,
                desktop="WinSta0\\" + desktop,
                job=self.job,
            )
            deadline = time.monotonic() + 8
            while not (root / "ready").exists():
                if self.process.poll() is not None or time.monotonic() >= deadline:
                    raise TimeoutError("Resident Windows shell session did not initialize")
                time.sleep(0.02)
            self.baseline = set(job_members(self.job))
            if self.process.pid not in self.baseline or any(
                psutil.Process(pid).name().lower() != "conhost.exe"
                for pid in self.baseline - {self.process.pid}
            ):
                raise RuntimeError("Unexpected resident Windows shell helper process")
        root = Path(self.directory.name)
        if set(job_members(self.job)) != self.baseline:
            raise RuntimeError("Previous product processes remain in the private shell job")
        payload = {k: env[k] for k in _native.PORT_KEYS}
        payload["receipt"] = receipt.name
        staged = root / "request.tmp"
        staged.write_text(json.dumps(payload), encoding="ascii")
        staged.replace(root / "request.json")
        return self.job, self.process

    def close(self):
        if self.directory is not None:
            (Path(self.directory.name) / "stop").touch()
        if self.process is not None:
            try:
                self.process.wait(timeout=2)
            except TimeoutError:
                pass
        if self.job is not None:
            self.job.close()
        if self.process is not None:
            self.process.close()
        if self.directory is not None:
            self.directory.cleanup()
        self.job = self.process = self.directory = None


def run_once(
    host, iteration, root, config, desktop, desktop_handle, jobs, resident=None, timeout_seconds=35
):
    home = root / host
    data = home / ("workspace/data" if host == "bundled" else "data")
    log = data / "user/logs/startup-metrics.jsonl"
    offset = log.stat().st_size if log.exists() else 0
    ports = available_ports()
    debugger = ports.pop()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            ("DEEPTUTOR_", "OPEN_DEEPTUTOR_", "ELECTRON_", "NODE_OPTIONS", "PYTHON")
        )
    }
    env.update(
        OPEN_DEEPTUTOR_ISOLATED="1",
        OPEN_DEEPTUTOR_TEST_HOME=str(home),
        DEEPTUTOR_HOME=str(data.parent),
        DEEPTUTOR_DATA_DIR=str(data),
        DEEPTUTOR_USER_DIR=str(data / "user"),
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        PYTHONPATH=str(home if host == "attached" else config["core"]),
        DEEPTUTOR_DESKTOP_PYTHON=config["python"],
        DEEPTUTOR_DESKTOP_LAZY_ROUTERS="1",
        DEEPTUTOR_DESKTOP_WARM_AFTER_HOME="1",
        NEXT_TELEMETRY_DISABLED="1",
        NO_PROXY="127.0.0.1,localhost",
        LUCERN_BENCH_DEBUG_PORT=debugger,
        LUCERN_BENCH_PYTHON=config["python"],
        LUCERN_BENCH_WEB=config["web"],
    )
    env.update(
        zip(
            (
                "DT_BACKEND_PORT",
                "DT_FRONTEND_PORT",
                "DT_SPLASH_PORT",
                "DT_EMBEDDING_PORT",
            ),
            ports,
            strict=True,
        )
    )
    env["SPLASH_PORT"] = env["DT_SPLASH_PORT"]
    browser = Path(config["binary" if host == "bundled" else "electron"])
    receipt = home / ("shortcut-dispatch-" + secrets.token_hex(12) + ".json")
    if host == "bundled":
        cmd = [
            str(browser),
            "--remote-debugging-port=" + debugger,
            "--remote-debugging-address=127.0.0.1",
            "--disable-background-networking",
            "--disable-component-update",
        ]
    else:
        cmd = [
            config["python"],
            "-S",
            str(Path(__file__).with_name("windows-startup-process.py")),
            config["shortcut"],
            str(receipt),
        ]
    row = {
        "host": host,
        "iteration": iteration,
        "runtimeId": config["runtimeId"],
        "observed": False,
        "graceful_exit": False,
        "available_ram_gib": round(psutil.virtual_memory().available / 2**30, 2),
    }
    job = None if resident else jobs.WindowsJob.desktop_lifetime()
    process = None
    try:
        psutil.cpu_percent()
        started = time.monotonic()
        if resident:
            job, process = resident.launch(env, home, desktop, config, receipt)
        else:
            process = _native.DesktopProcess(
                cmd,
                cwd=home / "desktop" if host == "attached" else home,
                env=env,
                desktop="WinSta0\\" + desktop,
                job=job,
            )
        created = process.created
        while time.monotonic() - started < timeout_seconds:
            metric = read_new_metric(log, offset)
            if metric is not None:
                break
            if process.poll() is not None and (host == "bundled" or process.poll() != 0):
                raise RuntimeError(f"Desktop launcher exited with {process.poll()}")
            time.sleep(0.075)
        else:
            try:
                row["page_state"] = [
                    {
                        "path": urlsplit(p["url"]).path,
                        "state": evaluate(
                            p,
                            "({visible:!document.hidden,ready:document.readyState,buttons:document.querySelectorAll('button').length, app:!!document.querySelector('[data-app-ready]')})",
                            debugger,
                        ),
                    }
                    for p in pages(debugger)
                    if urlsplit(p["url"]).hostname == "127.0.0.1"
                ]
            except (OSError, TimeoutError):
                pass
            raise TimeoutError(
                f"Desktop did not record a usable page within {timeout_seconds} seconds"
            )
        if metric["host"] != host:
            raise ValueError("Unexpected host telemetry")
        if host == "attached":
            dispatch = json.loads(receipt.read_text(encoding="ascii"))
            created = dispatch["created"]
            row["shell_dispatch_ms"] = round((created - dispatch["dispatched"]) * 1000)
        row.update(
            metric,
            observed=True,
            cpu_percent=psutil.cpu_percent(),
            process_to_sample_ms=round((time.time() - created) * 1000),
            process_creation_timestamp=created,
        )
        used = datetime.fromisoformat(metric["timestamp"].replace("Z", "+00:00")).timestamp()
        row["process_to_usable_ms"] = round((used - created) * 1000)
        if metric.get("first_frame_timestamp"):
            first_frame = datetime.fromisoformat(
                metric["first_frame_timestamp"].replace("Z", "+00:00")
            ).timestamp()
            row["process_to_first_frame_ms"] = round((first_frame - created) * 1000)
            if host == "attached":
                row["shell_dispatch_to_first_frame_ms"] = round(
                    (first_frame - dispatch["dispatched"]) * 1000
                )
        if host == "attached":
            row["shell_dispatch_to_usable_ms"] = round((used - dispatch["dispatched"]) * 1000)
        electron = browser_process(job, browser)
        row["electron_process_to_usable_ms"] = round((used - electron.create_time()) * 1000)
        # A zero Electron exit can still hide forced termination of the core.
        # The managed launcher uses its own stop protocol, without this marker.
        owned_before_exit = set(job_members(job))
        if host == "bundled":
            row["backend_clean_exit"] = False
        closing = time.monotonic()
        verify_and_quit(electron, debugger, row, desktop_handle)
        limit = time.monotonic() + 8
        retained = len(resident.baseline) if resident else 0
        while job.active_count() > retained and time.monotonic() < limit:
            time.sleep(0.05)
        members = set(job_members(job))
        row["owned_processes_after_quit"] = (
            len(members - resident.baseline) if resident else len(members)
        )
        row["close_ms"] = round(1000 * (time.monotonic() - closing))
        if host == "bundled":
            marker = data / "user/.runtime/clean-shutdown.json"
            closing_record = json.loads(marker.read_text(encoding="utf8"))
            row["backend_clean_exit"] = bool(
                closing_record.get("clean") is True
                and closing_record.get("pid") in owned_before_exit
                and marker.stat().st_mtime >= created
            )
        if resident and not resident.baseline <= members:
            raise RuntimeError("Resident shell session exited during the app run")
    except Exception as exc:
        row["diagnostic"] = f"{type(exc).__name__}: {exc}"
    finally:
        if resident:
            # A failed sample always gets a fresh shell/job for the next launch.
            if not row.get("graceful_exit") or row.get("owned_processes_after_quit") != 0:
                resident.close()
        else:
            job.close()
            if process is not None:
                try:
                    process.wait(timeout=8)
                finally:
                    process.close()
        receipt.unlink(missing_ok=True)
    return row


def processor_name():
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except OSError:
        return platform.processor()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New results directory")
    parser.add_argument("--samples", type=int, default=20, help="Runs per host, including failures")
    parser.add_argument(
        "--shell-session",
        choices=("fresh", "resident"),
        default="fresh",
        help="Use a new Shell STA per attached launch or keep one STA on the private desktop.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=35,
        help="Observation window per launch, including a first installation when requested.",
    )
    parser.add_argument("--host", choices=["both", "bundled", "attached"], default="both")
    parser.add_argument(
        "--load-context",
        required=True,
        help="Concurrent jobs or conditions during measurement",
    )
    args = parser.parse_args()
    if not 1 <= args.timeout_seconds <= 900:
        parser.error("--timeout-seconds must be between 1 and 900")
    if args.samples < 1:
        parser.error("--samples must be positive")
    root = args.fixture.resolve(strict=True)
    config = json.loads((root / "startup-fixture.json").read_text(encoding="utf8"))
    if config.get("protocol") != 2:
        parser.error("Unsupported startup fixture")
    config["attached_command"] = read_attached_shortcut(config, root)
    spec = importlib.util.spec_from_file_location(
        "benchmark_owned_job",
        Path(config["core"]) / "deeptutor/services/sandbox/win_job.py",
    )
    jobs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(jobs)
    args.output.mkdir()
    (args.output / "run.json").write_text(
        json.dumps(
            {
                **config,
                "began_utc": datetime.now(timezone.utc).isoformat(),
                "load_context": args.load_context,
                "shell_session": args.shell_session,
                "cpu": processor_name(),
                "physical_cores": psutil.cpu_count(logical=False),
                "logical_cores": psutil.cpu_count(),
                "physical_ram_gib": round(psutil.virtual_memory().total / 2**30, 2),
                "platform": platform.platform(),
                "cold_scope": "new desktop, backend, frontend, renderer; installed home and OS caches persist",
            },
            indent=2,
        ),
        encoding="utf8",
    )
    name = "LucernStartup" + secrets.token_hex(8)
    desktop = GUI.CreateDesktopW(name, None, None, 0, 0x01FF, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    success = True
    resident = ResidentShell(jobs) if args.shell_session == "resident" else None
    try:
        for host in ("bundled", "attached") if args.host == "both" else (args.host,):
            with (args.output / (host + ".jsonl")).open("x", encoding="utf8") as output:
                for i in range(args.samples):
                    row = run_once(
                        host,
                        i + 1,
                        root,
                        config,
                        name,
                        desktop,
                        jobs,
                        resident if host == "attached" else None,
                        args.timeout_seconds,
                    )
                    line = json.dumps(row)
                    print(line, file=output, flush=True)
                    print(line, flush=True)
                    action = row.get("action", {})
                    success &= bool(
                        row["observed"]
                        and row["graceful_exit"]
                        and (host != "bundled" or row.get("backend_clean_exit") is True)
                        and action.get("focused")
                        and action.get("hydrated")
                        and row.get("owned_processes_after_quit") == 0
                    )
                    time.sleep(0.6)
    finally:
        if resident:
            resident.close()
        GUI.CloseDesktop(desktop)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
