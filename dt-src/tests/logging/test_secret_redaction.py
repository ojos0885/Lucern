"""Common static vectors and the real Python file/console/SSE/exception boundaries."""

import io
import json
import logging
import os
from pathlib import Path
import stat
import sys
import threading
from types import SimpleNamespace
from urllib.parse import quote

import httpx
import pytest

from deeptutor.logging.configure import PrivateRotatingFileHandler
from deeptutor.logging.formatters import ConsoleFormatter, JsonlFormatter
from deeptutor.logging.redaction import (
    MARKER,
    SecretRedactionFilter,
    contains_secret,
    install_exception_hooks,
    redact_text,
)
from deeptutor.utils.secrets_vault import get_vault

GOLDEN = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/redaction_golden_vectors.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", GOLDEN["vectors"], ids=lambda c: c["id"])
def test_shared_static_vectors(case):
    result = redact_text(case["text"])
    assert all(v not in result for v in case["forbidden"])
    assert all(v in result for v in case["preserve"])
    assert contains_secret(case["text"]) == bool(case["forbidden"])
    assert redact_text(result) == result
    if case["forbidden"]:
        assert GOLDEN["marker"] in result


@pytest.fixture
def private_secret(tmp_path, monkeypatch):
    for name in ("DEEPTUTOR_VAULT_STDIN", "LUCERN_VAULT_KEY_FILE", "LUCERN_VAULT_PASSPHRASE_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "workspace"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "workspace/data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault/kek.json"))
    monkeypatch.setenv("LUCERN_VAULT_KEY", "42" * 32)
    secret = "myStudy2026! /example"
    vault = get_vault()
    stored = vault.seal(secret, aad_scope="webdav_sync")
    vault.live.clear()
    assert vault.unseal(stored, aad_scope="webdav_sync") == secret
    yield secret
    vault.lock()
    assert redact_text(secret) == secret


@pytest.mark.parametrize("formatter", [ConsoleFormatter, JsonlFormatter])
def test_live_credentials_query_and_traceback_are_scrubbed_with_or_without_filter(
    private_secret, formatter
):
    key = "AIza" + "x" * 35
    url = "https://fixture.invalid/?key=" + key
    response = httpx.Response(401, request=httpx.Request("GET", url))
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError:
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1, "value %s", (private_secret,), sys.exc_info()
        )
    record.log_context = {"stage": quote(private_secret, safe=""), "task_id": "test"}
    for before_filter in (True, False):
        if not before_filter:
            SecretRedactionFilter().filter(record)
        formatted = formatter().format(record)
        assert private_secret not in formatted and key not in formatted
        assert quote(private_secret, safe="") not in formatted
        assert "HTTPStatusError" in formatted and MARKER in formatted


def test_unhandled_exception_sinks_hide_live_values(private_secret, monkeypatch):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stderr", stream)
    for owner, name in ((sys, "excepthook"), (threading, "excepthook"), (sys, "unraisablehook")):
        monkeypatch.setattr(owner, name, getattr(owner, name))
    install_exception_hooks()
    value = RuntimeError(private_secret)
    args = SimpleNamespace(exc_type=RuntimeError, exc_value=value, exc_traceback=None)
    sys.excepthook(RuntimeError, value, None)
    threading.excepthook(args)
    sys.unraisablehook(args)
    assert stream.getvalue().count("RuntimeError") == 3
    assert stream.getvalue().count(MARKER) == 3 and private_secret not in stream.getvalue()


def test_rollover_seals_every_file_before_logging(tmp_path):
    from deeptutor.utils.secret_files import ensure_private_directory

    folder = ensure_private_directory(tmp_path / "logs")
    filename = folder / "private.jsonl"
    handler = PrivateRotatingFileHandler(filename, maxBytes=100, backupCount=2, encoding="utf-8")
    try:
        for _ in range(4):
            handler.handle(logging.makeLogRecord({"msg": "public log text " * 5}))
    finally:
        handler.close()
    files = list(folder.iterdir())
    assert len(files) == 3
    if os.name == "nt":
        import subprocess

        from deeptutor.utils.secret_files import _acl_tools

        icacls, _ = _acl_tools()
        shell = icacls.parent / "WindowsPowerShell/v1.0/powershell.exe"
        verify = """
$ErrorActionPreference = 'Stop'
$user=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
foreach ($f in (Get-ChildItem -LiteralPath $env:LUCERN_TEST_ROLLED_LOG_DIR)) {
  $acl=Get-Acl -LiteralPath $f.FullName
  $rules=@($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
  if (!$acl.AreAccessRulesProtected -or $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $user) { exit 1 }
  if ($rules[0].AccessControlType -ne 'Allow' -or $rules[0].FileSystemRights -ne 'FullControl') { exit 2 }
}
"""
        subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command", verify],
            env={"SystemRoot": os.environ["SystemRoot"], "LUCERN_TEST_ROLLED_LOG_DIR": str(folder)},
            check=True,
            capture_output=True,
        )
    else:
        assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in files)


def test_process_task_and_llama_forwarders_filter_before_any_optional_sink(private_secret):
    from deeptutor.api.utils.task_log_stream import _TaskScopedLogHandler
    from deeptutor.logging.adapters.llamaindex import LlamaIndexLogForwarder
    from deeptutor.logging.context import bind_log_context
    from deeptutor.logging.process_stream import ProcessLogHandler

    events = []
    source = logging.LogRecord(
        "fixture", logging.INFO, __file__, 1, "example: %s", (private_secret,), None
    )
    with bind_log_context(task_id="task", stage=private_secret):
        ProcessLogHandler(events.append).handle(source)
        _TaskScopedLogHandler(
            "task", SimpleNamespace(emit_process_log=lambda tid, event: events.append(event))
        ).handle(source)
    assert len(events) == 2
    assert all(
        private_secret not in json.dumps(event.to_dict()) and MARKER in event.message
        for event in events
    )
    target = logging.Logger("fixture-target", logging.INFO)
    stream = io.StringIO()
    target.addHandler(logging.StreamHandler(stream))
    raw = logging.LogRecord("llama_index", logging.INFO, __file__, 1, private_secret, (), None)
    LlamaIndexLogForwarder(target).handle(raw)
    assert stream.getvalue().strip() == MARKER


def test_loguru_forwarded_exception_is_scrubbed_before_a_plain_stdlib_sink(private_secret):
    loguru = pytest.importorskip("loguru").logger
    from deeptutor.logging.loguru_bridge import install_loguru_bridge

    target = logging.getLogger(__name__)
    stream = io.StringIO()
    sink = logging.StreamHandler(stream)
    target.addHandler(sink)
    prior = target.level
    try:
        target.setLevel(logging.INFO)
        install_loguru_bridge(logging.INFO)
        try:
            raise ValueError(private_secret)
        except ValueError:
            loguru.exception("forwarded {}", private_secret)
    finally:
        target.removeHandler(sink)
        target.setLevel(prior)
        sink.close()
    assert "ValueError" in stream.getvalue() and MARKER in stream.getvalue()
    assert private_secret not in stream.getvalue()


def test_installed_access_log_handler_does_not_leak_raw_arguments(private_secret, monkeypatch):
    from deeptutor.api import main

    logger = main._access_logger
    handler = next(h for h in logger.handlers if getattr(h, "_deeptutor_access_handler", False))
    stream = io.StringIO()
    monkeypatch.setattr(handler, "stream", stream)
    logger.info("request %s finished", private_secret)
    assert MARKER in stream.getvalue() and private_secret not in stream.getvalue()
