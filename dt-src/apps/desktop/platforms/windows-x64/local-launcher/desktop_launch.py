"""Own the native desktop entry. The window requests services after it obtains its single-instance lock."""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

DESKTOP = Path(__file__).resolve().parent
HOME = DESKTOP.parent
_service_job = None


def log(message):
    (HOME / "desktop-profile").mkdir(exist_ok=True)
    with (HOME / "desktop-profile/restore.log").open("a", encoding="utf-8") as out:
        out.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")


def spawn(args, env, *, foreground=False):
    startup = subprocess.STARTUPINFO()
    if foreground:
        # The shortcut hides its console. Override that inherited show state for the actual app.
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 1  # SW_SHOWNORMAL
    if not foreground:
        env = {**env, "PYTHONPATH": str(HOME)}
    if not foreground and _service_job is not None:
        # The native host holds this helper's stdin open. Its one Windows Job
        # owns every service from before its first instruction until full quit.
        process = subprocess.Popen(
            args,
            cwd=DESKTOP,
            env=env,
            startupinfo=startup,
            creationflags=subprocess.CREATE_NO_WINDOW | 0x4,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _service_job.attach_and_resume(process.pid)
        except BaseException:
            process.kill()
            process.wait()
            raise
        return process
    if not foreground:
        args = [sys.executable, "-S", "-m", "deeptutor.runtime.owned_process", *args]
    return subprocess.Popen(args, cwd=DESKTOP, env=env, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def native_window():
    electron = DESKTOP / "node_modules/electron/dist/electron.exe"
    # A managed local installation can keep its verified desktop engine on the runtime drive.
    location = DESKTOP / "native/runtime.json"
    if location.is_file():
        candidate = Path(json.loads(location.read_text("utf-8"))["executable"])
        if not candidate.is_absolute() or candidate.name.lower() not in {"deeptutor.exe", "lucern.exe", "electron.exe"}:
            raise RuntimeError("桌面组件路径无效，请修复 Lucern 安装。")
        electron = candidate
    if not electron.is_file():
        raise RuntimeError("桌面组件缺失，请修复 Lucern 安装。")
    env = {**os.environ, "DEEPTUTOR_HOME": str(HOME), "DEEPTUTOR_DESKTOP_PYTHON": sys.executable}
    env.pop("ELECTRON_RUN_AS_NODE", None)
    spawn([str(electron), str(DESKTOP)], env, foreground=True)


def prepare_services():
    ports = importlib.import_module("pick-ports")
    if hasattr(ports, "select_ports"):
        values = ports.select_ports()
        if "blocked" in values.values():
            raise RuntimeError("未找到可用的本地服务端口。")
        ports.save_ports(values)
    else:
        # The earlier local install ships a CLI picker that already saves both files.
        from contextlib import redirect_stdout
        from io import StringIO

        with redirect_stdout(StringIO()):
            if ports.main():
                raise RuntimeError("未找到可用的本地服务端口。")
        values = json.loads((HOME / "data/ports.json").read_text(encoding="utf-8"))
    back, front, page = (int(values[k]) for k in ("BACKEND_PORT", "FRONTEND_PORT", "SPLASH_PORT"))
    env = {
        **os.environ,
        "DEEPTUTOR_DESKTOP_INSTANCE": os.urandom(24).hex(),
        "SPLASH_PORT": str(page),
        "BACKEND_PORT": str(back),
        "FRONTEND_PORT": str(front),
        "DEEPTUTOR_HOME": str(HOME),
        "DEEPTUTOR_API_BASE_URL": f"http://127.0.0.1:{back}",
    }
    cache_hook = HOME / "scripts/desktop-node-cache.cjs"
    if cache_hook.is_file():
        env["NODE_COMPILE_CACHE"] = str(HOME / "desktop-profile" / "node-bytecode")
        preload = "--require=" + json.dumps(cache_hook.as_posix())
        env["NODE_OPTIONS"] = " ".join(filter(None, [env.get("NODE_OPTIONS", ""), preload]))
    defer_models = env.get("DEEPTUTOR_DESKTOP_WARM_AFTER_HOME") == "1"
    if defer_models:
        # The service can report health immediately. Its first real request shares
        # the model load with the retrieval warm-up dispatched by the desktop.
        env.setdefault("LOCAL_EMBED_PRELOAD", "0")
        env.setdefault("LOCAL_RERANK_PRELOAD", "0")
    embed = HOME / "local-embed/start-embed.cmd"
    if embed.is_file():
        splash = importlib.import_module("splash-server")
        if not splash._probe(splash.EMBEDDING_PORT, 0.035):
            spawn([os.environ["COMSPEC"], "/d", "/c", "call", str(embed)], env)
    warm = values["BACKEND_STATE"] == values["FRONTEND_STATE"] == "ours"
    if not warm:
        spawn([os.environ["COMSPEC"], "/d", "/c", "call", str(DESKTOP / "fast-start.cmd")], env)
    # The current native host has a local splash and can test both real HTTP services in parallel.
    native_probe = bool(
        env.get("DEEPTUTOR_DESKTOP_NATIVE_ENTRY") == "1"
        and (HOME / "deeptutor/api/desktop_server.py").is_file()
    )
    ready = (
        warm
        and not native_probe
        and importlib.import_module("splash-server")._entry_state().get("learning_ready", False)
    )
    if not ready and not native_probe:
        ensure_startup_page(page, env)
    url = f"http://127.0.0.1:{front}/chat" if ready else f"http://127.0.0.1:{page}/"
    log("native window opened chat directly" if ready else "native window opened startup status")
    result = {
        "url": url,
        "backend": back,
        "frontend": front,
        "splash": page,
        "native_probe": native_probe,
    }
    if defer_models and values["BACKEND_STATE"] != "ours":
        result["warmup"] = {"port": back, "instance": env["DEEPTUTOR_DESKTOP_INSTANCE"]}
    return result


def ensure_startup_page(port, env):
    splash = importlib.import_module("splash-server")
    if splash._probe(port, 0.035):
        return
    # A separate --startup-page helper starts after ports.json was written.
    # Give its server the exact port being probed even when the parent has no port environment.
    child = spawn(
        [sys.executable, str(DESKTOP / "splash-server.py")], {**env, "SPLASH_PORT": str(port)}
    )
    deadline = time.monotonic() + 5
    while not splash._probe(port, 0.035):
        if child.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("启动进度页未能就绪，请重试。")
        time.sleep(0.04)


def main():
    (HOME / "data").mkdir(exist_ok=True)
    if sys.argv[1:] == ["--services"]:
        if os.environ.get("DEEPTUTOR_DESKTOP_PARENT_PIPE") == "1":
            global _service_job
            sys.path.insert(0, str(HOME))
            from deeptutor.services.sandbox.win_job import WindowsJob

            _service_job = WindowsJob.desktop_lifetime()
            try:
                print(json.dumps(prepare_services(), ensure_ascii=True), flush=True)
                sys.stdin.buffer.read()
            finally:
                _service_job.close()
                _service_job = None
        else:
            print(json.dumps(prepare_services(), ensure_ascii=True))
    elif sys.argv[1:] == ["--startup-page"]:
        values = json.loads((HOME / "data/ports.json").read_text(encoding="utf-8"))
        ensure_startup_page(int(values["SPLASH_PORT"]), os.environ.copy())
        print("{}")
    elif sys.argv[1:] == ["--maintenance"]:
        from local_services import maintenance_connection

        print(json.dumps(maintenance_connection(HOME), ensure_ascii=True))
    elif sys.argv[1:] == ["--stop"]:
        from local_services import stop_owned
        result = stop_owned(HOME)
        log("native full quit: " + json.dumps(result, ensure_ascii=True))
        print(json.dumps(result, ensure_ascii=True))
    elif not sys.argv[1:]:
        native_window()
    else:
        raise ValueError("Unknown desktop operation")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log(f"桌面操作失败：{exc}")
        if sys.argv[1:]:
            print(str(exc), file=sys.stderr)
        else:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, str(exc), "Lucern", 0x10)
        sys.exit(1)
