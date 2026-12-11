"""Offline, allowlisted diagnostics. Both preview and ZIP use the same audited bytes."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, TimeoutError
from datetime import datetime, timezone
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import socket
from threading import BoundedSemaphore, Lock, Thread
import time
import zipfile

from deeptutor.__version__ import __version__
from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.utils.secret_files import checked_private_path
from deeptutor.utils.secrets_vault import get_vault

MAX_RAW = 5_000_000
MAX_ZIP = 2_000_000
MAX_TAIL = 256_000
TIMEOUT = 10.0
_WORKERS = BoundedSemaphore(2)
_PROVIDERS = {}
_PROVIDER_LOCK = Lock()
_MEMBERS = frozenset(
    {
        "manifest.json",
        "README.txt",
        "system/environment.json",
        "checks/doctor_setup.json",
        "checks/doctor_runtime.json",
        "checks/local_doctor.json",
        "checks/readiness.json",
        "config/sanitized_snapshot.json",
        "telemetry/beta_health.json",
        "logs/backend_tail.jsonl",
        "logs/desktop_runtime_tail.log",
    }
)

_EMAIL = re.compile(r"(?i)\b[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b")
_HOME = re.compile(
    r"(?i)(?:[A-Z]:[\\/]+(?:Users|Documents and Settings)[\\/]+|/(?:Users|home)/)[^/\\\s\"'<>]+"
)
_SID = re.compile(r"(?i)\bS-1-(?:\d+-){1,14}\d+\b")
_MAC = re.compile(r"(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b")
_IP = re.compile(r"(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![\w.])")
_NO_EXPORT = {
    "credential": re.compile(
        r"(?i)(?:(?:sk-(?!no-key-required\b)|gsk_|gh[pousr]_|github_pat_|hf_|tvly-|dt_(?:clip|lan)_|lxp_|dc_)[a-z\d_-]{8,}|AIza[\w-]{30,}|AKIA[A-Z0-9]{16}|\bSCT[a-z\d]{16,}|\b[a-f\d]{32}\.[a-z\d]{12,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+)"
    ),
    "ciphertext": re.compile(r"(?i)\b(?:lucern-(?:vault|dpapi):v\d+:|enc:(?:dpapi|local):v\d+:)"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "userinfo": re.compile(r"(?i)[a-z][a-z0-9+.-]*://[^/?#\s\"<>]*@"),
    "authorization": re.compile(r"(?i)\bBearer\s+(?!\[REDACTED\]|<REDACTED>|\*{3})[a-z\d._~+/=-]+"),
    "email": _EMAIL,
    "home_path": _HOME,
    "sid": _SID,
    "mac": _MAC,
}


class DiagnosticsRedactionGateError(RuntimeError):
    code = "diagnostics_redaction_gate_blocked"

    def __init__(self, member_name: str, rule_id: str):
        self.member_name = member_name if member_name in _MEMBERS else "unknown"
        self.rule_id = rule_id
        super().__init__(self.code)


class DiagnosticsLimitError(RuntimeError):
    code = "diagnostics_bundle_limit"


def register_diagnostics_provider(name: str, provider: Callable[[], dict]) -> None:
    """Register a local A2 read-only summary under checks/local_doctor.json."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name) or not callable(provider):
        raise ValueError("Invalid diagnostics provider")
    with _PROVIDER_LOCK:
        if name in _PROVIDERS and _PROVIDERS[name] is not provider:
            raise ValueError("Diagnostics provider is already registered")
        if len(_PROVIDERS) >= 16 and name not in _PROVIDERS:
            raise ValueError("Too many diagnostics providers")
        _PROVIDERS[name] = provider


def _private_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
        return ip.is_private and not ip.is_loopback
    except ValueError:
        return False


def _local_identifiers(data_root=None):
    roots = [
        (str(data_root or get_runtime_data_root()), "<DATA_ROOT>"),
        (os.environ.get("DEEPTUTOR_HOME", ""), "<APP_ROOT>"),
        (str(Path.home()), "<USER_HOME>"),
    ]
    parts = set()
    for root, mark in roots:
        if len(root) > 2:
            for part in (root, root.replace("\\", "/"), root.replace("\\", "\\\\")):
                parts.add((part, mark))
    name = socket.gethostname()
    if len(name) > 2 and name.lower() != "localhost":
        parts.add((name, "<HOST>"))
    return sorted(parts, key=lambda pair: -len(pair[0]))


def scrub_identifiers(text, data_root=None):
    for name, replacement in _local_identifiers(data_root):
        text = re.sub(re.escape(name), replacement, text, flags=re.I)
    for pattern in (_EMAIL, _HOME, _SID, _MAC):
        text = pattern.sub("<PRIVATE>", text)
    return _IP.sub(lambda m: "<LAN_IP>" if _private_ip(m[0]) else m[0], text)


class DiagnosticsRedactionGate:
    def __init__(self, data_root):
        self.root = data_root

    def scrub(self, member, value):
        from deeptutor.logging.redaction import redact_text

        if member not in _MEMBERS:
            raise DiagnosticsRedactionGateError("unknown", "member")
        if isinstance(value, bytes):
            try:
                value = value.decode("utf-8")
            except UnicodeError:
                raise DiagnosticsRedactionGateError(member, "encoding") from None
        if not isinstance(value, str) or "\0" in value:
            raise DiagnosticsRedactionGateError(member, "binary")
        return scrub_identifiers(redact_text(value), self.root)

    def verify(self, member, text):
        from deeptutor.logging.redaction import contains_secret

        for rule, pattern in _NO_EXPORT.items():
            if pattern.search(text):
                raise DiagnosticsRedactionGateError(member, rule)
        if any(_private_ip(match[0]) for match in _IP.finditer(text)):
            raise DiagnosticsRedactionGateError(member, "lan_ip")
        if any(value.casefold() in text.casefold() for value, _ in _local_identifiers(self.root)):
            raise DiagnosticsRedactionGateError(member, "local_identifier")
        if get_vault().live.contains(text) or contains_secret(text):
            raise DiagnosticsRedactionGateError(member, "credential")


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def _tail(path):
    checked_private_path(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        return None
    with path.open("rb") as handle:
        size = handle.seek(0, 2)
        start = max(0, size - MAX_TAIL)
        handle.seek(start)
        data = handle.read(MAX_TAIL)
    if start:
        data = data.partition(b"\n")[2]
    return b"\n".join(data.splitlines()[-500:])


def _log_events(raw, member, gate):
    """Free-form application logs may contain document text. Retain only diagnostic events."""
    safe = gate.scrub(member, raw)
    levels = {"DEBUG", "INFO", "WARNING", "WARN", "ERROR", "CRITICAL", "FATAL"}
    categories = (
        "timeout",
        "startup",
        "shutdown",
        "ready",
        "retry",
        "crash",
        "unavailable",
        "failed",
    )
    result = []
    for line in safe.splitlines()[-500:]:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            event = None
        event = event if isinstance(event, dict) else {}
        level = str(event.get("levelname", event.get("level", ""))).upper()
        if level not in levels:
            found = re.search(r"\b(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)\b", line, re.I)
            level = found[0].upper() if found else "INFO"
        lowered = line.lower()
        category = next((tag for tag in categories if tag in lowered), "message")
        result.append(json.dumps({"level": level, "event": category}, separators=(",", ":")))
    return "\n".join(result) + ("\n" if result else "")


def _summary(provider):
    """A2 hooks return static metric names with numeric, boolean or known state values."""
    states = {
        "ok",
        "healthy",
        "warning",
        "critical",
        "normal",
        "pressure",
        "suspended",
        "unknown",
        "unavailable",
        "disabled",
        "enabled",
        "active",
        "inactive",
        "safe_mode",
        "wal",
        "delete",
    }

    def project(obj, depth):
        if depth > 4:
            raise DiagnosticsLimitError()
        if type(obj) is dict and len(obj) <= 64:
            return {
                k: project(v, depth + 1)
                for k, v in obj.items()
                if isinstance(k, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,39}", k)
            }
        if obj is None or type(obj) in (float, int, bool):
            return obj
        if isinstance(obj, str) and obj.lower() in states:
            return obj.lower()
        return "unknown"

    return project(provider(), 0)


class DiagnosticsBundleBuilder:
    def __init__(self, *, data_root: Path | None = None):
        self.root = Path(data_root) if data_root is not None else get_runtime_data_root()

    def _build(self, include_beta_telemetry, include_logs, desktop_log_tail, *, archive):
        from deeptutor.services.repository_updates import REPOSITORY_URL

        from .bundle_checks import collect_checks, environment_summary

        deadline = time.monotonic() + TIMEOUT

        def checkpoint():
            if time.monotonic() >= deadline:
                raise DiagnosticsLimitError()

        moment = datetime.now(timezone.utc)
        filename = "lucern-diagnostics-" + moment.strftime("%Y%m%d") + ".zip"
        gate = DiagnosticsRedactionGate(self.root)
        members = {}
        meta = []
        scrubs = 0
        total = 0

        def add(name, raw):
            nonlocal total, scrubs
            checkpoint()
            if name not in _MEMBERS:
                raise DiagnosticsRedactionGateError("unknown", "member")
            if len(raw) > MAX_RAW - total:
                raise DiagnosticsLimitError()
            cleaned = gate.scrub(name, raw)
            gate.verify(name, cleaned)
            encoded = cleaned.encode("utf-8")
            total += len(encoded)
            if total > MAX_RAW:
                raise DiagnosticsLimitError()
            scrubs += int(cleaned != raw)
            members[name] = encoded
            meta.append(
                {"name": name, "size": len(encoded), "sha256": hashlib.sha256(encoded).hexdigest()}
            )

        env = environment_summary(self.root)
        add("system/environment.json", _json(env))
        with _PROVIDER_LOCK:
            hooks = dict(_PROVIDERS)
        for name, check in collect_checks(self.root, include_beta_telemetry):
            checkpoint()
            if name == "checks/local_doctor.json" and hooks:
                check["providers"] = {}
                for key, hook in hooks.items():
                    checkpoint()
                    check["providers"][key] = _summary(hook)
            add(name, _json(check))
        if include_logs:
            backend = _tail(self.root / "user/logs/deeptutor.jsonl")
            for name, raw in (
                ("logs/backend_tail.jsonl", backend),
                ("logs/desktop_runtime_tail.log", desktop_log_tail),
            ):
                if raw is None:
                    continue
                if len(raw) > MAX_TAIL or (
                    isinstance(raw, str) and len(raw.encode("utf-8")) > MAX_TAIL
                ):
                    raise DiagnosticsLimitError()
                lines = _log_events(raw, name, gate)
                scrubs += int(bool(raw) and lines != raw)
                add(name, lines)

        add(
            "README.txt",
            "Lucern diagnostics / 澄灯诊断包\n"
            "Environment, read-only checks, configuration summary and selected logs or telemetry.\n"
            "环境与只读检查、配置摘要，以及所选日志和遥测。已执行双重脱敏检查，可随 GitHub Issue 附上。\n"
            + REPOSITORY_URL
            + "/issues\n",
        )
        report = {
            "passed": True,
            "pass1_scrubs": scrubs,
            "pass2_findings": 0,
            "zero_leak_verified": True,
        }
        versions = {
            "app": __version__,
            "core": __version__,
            "python": platform.python_version(),
            "os": platform.system(),
            "arch": platform.machine(),
        }
        manifest = {
            "schema": "lucern.diagnostics.v1",
            "created_utc": moment.isoformat(),
            **versions,
            "members": meta.copy(),
            "redaction_gate": report,
        }
        add("manifest.json", _json(manifest))
        checkpoint()
        if not archive:
            return {
                "filename": filename,
                "members": [{**m, "content": members[m["name"]].decode()} for m in meta],
                "redaction_gate": report,
                "environment": versions,
            }
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as destination:
            for name, content in members.items():
                checkpoint()
                destination.writestr(name, content)
        checkpoint()
        if output.tell() > MAX_ZIP:
            raise DiagnosticsLimitError()
        return filename, output.getvalue()

    def _bounded(self, *options, archive):
        if not _WORKERS.acquire(blocking=False):
            raise DiagnosticsLimitError()
        future = Future()

        def worker():
            try:
                future.set_result(self._build(*options, archive=archive))
            except Exception as exc:
                future.set_exception(exc)
            finally:
                _WORKERS.release()

        Thread(target=worker, daemon=True).start()
        try:
            return future.result(timeout=TIMEOUT)
        except TimeoutError:
            raise DiagnosticsLimitError() from None

    def preview(self, *, include_beta_telemetry=True, include_logs=True, desktop_log_tail=None):
        return self._bounded(include_beta_telemetry, include_logs, desktop_log_tail, archive=False)

    def export(self, *, include_beta_telemetry=True, include_logs=True, desktop_log_tail=None):
        return self._bounded(include_beta_telemetry, include_logs, desktop_log_tail, archive=True)
