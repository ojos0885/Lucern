"""Stop this desktop home's services, including startup wrappers that have not bound a port yet."""
import http.client
import os
from pathlib import Path
import re
import time
import urllib.request

import psutil


def canonical(path):
    return os.path.normcase(os.path.normpath(str(path)))


class ServiceOwner:
    def __init__(self, home):
        self.home = canonical(home)
        desktop = home / "desktop"
        fast = desktop / "fast-start.cmd"
        config = fast.read_text("utf-8-sig") if fast.is_file() else ""
        web = re.search(r'^\s*set "WEB=([^"]+)"', config, re.I | re.M)
        self.frontend = canonical(Path(web[1]) / "server.js") if web and Path(web[1]).is_absolute() else None
        self.node = canonical(home / "node/node.exe")
        self.embedding = canonical(home / "local-embed/server.py")
        self.splash = canonical(desktop / "splash-server.py")
        self.scripts = {canonical(fast), canonical(home / "local-embed/start-embed.cmd")}

    def classify(self, process):
        name = (process.info["name"] or "").lower()
        if name not in {"python.exe", "pythonw.exe", "node.exe", "cmd.exe"}:
            return None
        args = process.cmdline()
        if not args:
            return None
        paths = [canonical(value.strip('"')) for value in args]
        if name.startswith("python"):
            if any(
                args[i : i + 2] == ["-m", "deeptutor.runtime.owned_process"]
                for i in range(len(args) - 1)
            ) and self.scripts.intersection(paths):
                env = {k.upper(): v for k, v in process.environ().items()}
                return "launcher" if canonical(env.get("DEEPTUTOR_HOME", "")) == self.home else None
            if self.splash in paths[1:]:
                return "startup-page"
            if self.embedding in paths[1:]:
                return "embedding"
            if not any(args[i:i+3] == ["-m", "uvicorn", "deeptutor.api.main:app"] for i in range(len(args)-2)):
                return None
            role = "backend"
        elif name == "node.exe":
            env = {k.upper(): v for k, v in process.environ().items()}
            node = canonical(env["DEEPTUTOR_NODE"]) if env.get("DEEPTUTOR_NODE") else self.node
            if canonical(process.exe()) != node:
                return None
            web = env.get("DEEPTUTOR_WEB_DIR")
            server = canonical(Path(web) / "server.js") if web else self.frontend
            if not server or server not in paths[1:]:
                # Old launchers did not export WEB. After an upgrade, verify the
                # still-running build by the app-owned Node, home, cwd and marker.
                directory = Path(process.cwd()).resolve()
                if not (
                    node == self.node and canonical(directory.parent) == self.home
                    and directory.name.lower().startswith("runtime-")
                    and canonical(directory / "server.js") in paths[1:]
                    and (directory / ".desktop-relative-api").is_file()
                    and (directory / ".next" / "BUILD_ID").is_file()
                ):
                    return None
            role = "frontend"
        else:
            # Only the explicitly launched bootstrap commands, never arbitrary interactive shells.
            if len(args) < 5 or [a.lower() for a in args[1:4]] != ["/d", "/c", "call"] or paths[4] not in self.scripts:
                return None
            role = "startup"
        env = process.environ()
        home = next((v for k, v in env.items() if k.upper() == "DEEPTUTOR_HOME"), "")
        return role if home and canonical(home) == self.home else None


def owned_processes(owner):
    found = []
    for process in psutil.process_iter(["name"]):
        try:
            role = owner.classify(process)
            if role:
                found.append((process, role))
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    return found


def backend_connections(processes):
    for process, role in processes:
        if role != "backend":
            continue
        try:
            args = process.cmdline()
            port = int(args[args.index("--port") + 1])
            instance = process.environ().get("DEEPTUTOR_DESKTOP_INSTANCE")
            if instance and 0 < port <= 65535:
                yield process, port, instance
        except (ValueError, IndexError, psutil.Error, OSError):
            continue


def maintenance_connection(home):
    for _, port, instance in backend_connections(owned_processes(ServiceOwner(home))):
        return {"port": port, "instance": instance}
    raise RuntimeError("The running service has no available desktop maintenance connection.")


def _wait_for_settlement(processes, timeout=23.0):
    endpoints = {(port, instance) for _, port, instance in backend_connections(processes)}
    # The title stream has a 20-second deadline. Leave time for the durable usage write.
    deadline = time.monotonic() + timeout
    pending = set()
    while endpoints and time.monotonic() < deadline:
        for endpoint in tuple(endpoints):
            port, instance = endpoint
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=.5)
            try:
                connection.request("GET", "/health/desktop-settlement", headers={"X-DeepTutor-Instance": instance})
                if connection.getresponse().status == 202:
                    pending.add(endpoint)
                else:
                    endpoints.discard(endpoint)
            except (OSError, http.client.HTTPException):
                if endpoint not in pending:
                    endpoints.discard(endpoint)
            finally:
                connection.close()
        if endpoints:
            time.sleep(.12)


def _shutdown_backends(processes):
    waiting = []
    for process, port, token in backend_connections(processes):
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/internal/maintenance/shutdown",
                method="POST",
                headers={"X-DeepTutor-Instance": token},
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=1) as response:
                if response.status == 202:
                    waiting.append(process)
        except (ValueError, IndexError, OSError, psutil.Error):
            continue
    if waiting:
        psutil.wait_procs(waiting, timeout=1.5)


def stop_owned(home):
    owner = ServiceOwner(home)
    checked_settlement = False
    stopped = {}
    deadline = time.monotonic() + 14
    quiet_since = None
    while time.monotonic() < deadline:
        live = owned_processes(owner)
        if not live:
            if quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= .15:
                return {"stopped": sorted(set(stopped.values())), "process_count": len(stopped)}
            time.sleep(.05)
            continue
        if not checked_settlement:
            start = time.monotonic()
            _wait_for_settlement(live)
            _shutdown_backends(live)
            deadline += time.monotonic() - start
            checked_settlement = True
        quiet_since = None
        # Snapshot descendants while the proven parent still exists. psutil checks
        # PID plus creation time before terminating, including after a PID is reused.
        targets = {}
        for process, role in live:
            try:
                for child in process.children(recursive=True):
                    targets[child] = role
                targets[process] = role
            except psutil.NoSuchProcess:
                continue
        for process, role in targets.items():
            try:
                process.terminate()
                stopped[process.pid] = role
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(targets, timeout=1)
    raise RuntimeError("部分本地服务仍在退出，请重试。")
