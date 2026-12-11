"""Verify the attached host's service owner against native Windows process handles."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import psutil
import pytest


@pytest.mark.skipif(os.name != "nt", reason="Requires Windows Job Objects")
@pytest.mark.parametrize("close", ["stdin", "terminated-owner"])
def test_attached_job_reclaims_service_descendants(tmp_path, close):
    project = Path(__file__).resolve().parents[2]
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    shutil.copyfile(
        project / "apps/desktop/platforms/windows-x64/local-launcher/desktop_launch.py",
        desktop / "desktop_launch.py",
    )
    proof = tmp_path / "service-pids"
    service = tmp_path / "service.py"
    service.write_text(
        "import os, subprocess, sys, time\n"
        "from pathlib import Path\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "Path(sys.argv[1]).write_text(f'{os.getpid()} {child.pid}')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    # Only replace the service command. Admission, suspended creation, assignment
    # to the Job, stdin handling and abrupt process termination use production code.
    bootstrap = (
        "import desktop_launch as launcher, os, sys\n"
        "command = [sys.executable, *sys.argv[1:]]\n"
        "launcher.prepare_services = lambda: {'pid': launcher.spawn("
        "command, os.environ.copy()).pid}\n"
        "sys.argv = [launcher.__file__, '--services']\n"
        "launcher.main()\n"
    )
    env = dict(os.environ, PYTHONPATH=str(project), DEEPTUTOR_DESKTOP_PARENT_PIPE="1")
    with subprocess.Popen(
        [sys.executable, "-c", bootstrap, str(service), str(proof)],
        cwd=desktop,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as owner:
        try:
            deadline = time.monotonic() + 10
            while not proof.exists() and time.monotonic() < deadline and owner.poll() is None:
                time.sleep(0.03)
            assert proof.exists(), (
                owner.stderr.read().decode()
                if owner.poll() is not None
                else "Service did not start"
            )
            members = [psutil.Process(int(pid)) for pid in proof.read_text().split()]
            assert len(members) == 2 and all(proc.is_running() for proc in members)
            if close == "stdin":
                owner.stdin.close()
            else:
                owner.terminate()
            owner.wait(timeout=8)
            _, alive = psutil.wait_procs(members, timeout=8)
            assert not alive
        finally:
            if owner.poll() is None:
                owner.kill()


def test_diagnostic_startup_server_listens_on_the_selected_loopback_port(tmp_path, monkeypatch):
    import importlib.util
    import json
    import os
    from pathlib import Path
    import socket
    import subprocess
    import sys
    from urllib.request import ProxyHandler, build_opener

    launcher_dir = (
        Path(__file__).resolve().parents[2] / "apps/desktop/platforms/windows-x64/local-launcher"
    )
    spec = importlib.util.spec_from_file_location(
        "fixture_diagnostic_launcher", launcher_dir / "desktop_launch.py"
    )
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.syspath_prepend(str(launcher_dir))

    with socket.socket() as chosen, socket.socket() as alternate:
        chosen.bind(("127.0.0.1", 0))
        alternate.bind(("127.0.0.1", 0))
        port = chosen.getsockname()[1]
        inherited_port = alternate.getsockname()[1]
    children = []

    def spawn(args, env):
        child = subprocess.Popen(
            args, cwd=tmp_path, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        children.append(child)
        return child

    monkeypatch.setattr(launcher, "spawn", spawn)
    env = {**os.environ, "DEEPTUTOR_HOME": str(tmp_path), "SPLASH_PORT": str(inherited_port)}
    try:
        launcher.ensure_startup_page(port, env)
        with build_opener(ProxyHandler({})).open(
            f"http://127.0.0.1:{port}/health", timeout=2
        ) as health:
            assert json.load(health)["service"] == "deeptutor-splash"
    finally:
        for child in children:
            child.terminate()
            child.wait(timeout=5)
