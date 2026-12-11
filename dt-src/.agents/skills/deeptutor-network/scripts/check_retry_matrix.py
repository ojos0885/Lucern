"""Exercise the existing provider/stream/billing fault tests without a model key."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[4]
TEST_DIR = "tests/services/llm/"
FILES = ("test_error_mapping.py", "test_provider_retry_classification.py",
         "test_stream_terminal_accounting.py", "test_ledger_concurrent_bootstrap.py")
REQUIRED = {
    "rate-limit": "test_map_error_preserves_retry_after_header",
    "server-error/timeout": "test_transient_errors_still_retry",
    "permanent-error": "test_permanent_error_with_status_digits_is_not_retried",
    "partial-stream": "test_transport_failure_is_not_hidden_by_partial_json",
    "cancel": "test_actual_cancellation_before_terminal_remains_interrupted",
    "usage-trailer": "test_real_labeled_step_consumes_usage_trailer_before_terminal_close",
    "duplicate-delivery": "test_simultaneous_first_writers_and_duplicate_delivery",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="dt-retry-") as isolated:
        env = {**os.environ, "DEEPTUTOR_HOME": isolated, "PYTHONDONTWRITEBYTECODE": "1",
               "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
        command = [sys.executable, "-m", "pytest", "-p", "asyncio", "-p", "no:cacheprovider",
                   "-q", "-rA", "--disable-warnings", "--basetemp", str(Path(isolated) / "tests")]
        try:
            run = subprocess.run(command + [TEST_DIR + name for name in FILES], cwd=PROJECT, env=env,
                                 capture_output=True, text=True, encoding="utf8", errors="replace", timeout=55)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False))
            return 2
    passed = re.findall(r"^PASSED\s+\S+::(test_[^\s\[]+)", run.stdout, re.MULTILINE)
    groups = {name: test in passed for name, test in REQUIRED.items()}
    ok = run.returncode == 0 and all(groups.values())
    report = {"status": "PASS" if ok else "FAIL", "groups": groups, "passed_tests": len(passed)}
    if not ok:
        report["test_output"] = (run.stdout + run.stderr)[-2400:]
    print(json.dumps(report, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
