"""Run one desktop service tree in a Windows kill-on-close Job Object."""

from __future__ import annotations

import os
import subprocess
import sys
import time


def main(argv: list[str] | None = None) -> int:
    command = sys.argv[1:] if argv is None else argv
    if os.name != "nt" or not command:
        raise ValueError("Expected a Windows desktop child command.")
    from deeptutor.services.sandbox.win_job import WindowsJob

    job = WindowsJob.desktop_lifetime()
    process = None
    try:
        # Assign before its primary thread can run or create a descendant.
        process = subprocess.Popen(
            command,
            stdin=sys.stdin,
            stdout=sys.stdout,
            stderr=sys.stderr,
            creationflags=0x00000004 | subprocess.CREATE_NO_WINDOW,
        )
        job.attach_and_resume(process.pid)
        code = process.wait()
        while code == 0 and job.active_count():
            time.sleep(0.1)
        return code
    finally:
        if process is not None and process.poll() is None:
            process.kill()
        job.close()


if __name__ == "__main__":
    raise SystemExit(main())
