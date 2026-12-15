"""Environment boundaries for application helpers and opt-in learner subprocesses."""

from collections.abc import Mapping
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

_PRIVATE_NAME = re.compile(
    r"(?:PASSWORD|PASSWD|SECRET|TOKEN|CREDENTIAL|API_?KEY|ACCESS_?KEY|PRIVATE_?KEY|AUTHORIZATION|COOKIE)",
    re.I,
)
_LOADER_KEYS = {
    "PYTHONPATH",
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "PYTHONINSPECT",
    "PYTHONUSERBASE",
    "LD_LIBRARY_PATH",
    "LD_PRELOAD",
    "BASH_ENV",
    "ENV",
    "NODE_OPTIONS",
    "PERL5OPT",
    "RUBYOPT",
    "GIT_CONFIG_PARAMETERS",
    "SSH_AUTH_SOCK",
    "GIT_ASKPASS",
    "SSH_ASKPASS",
}
_SANDBOX_KEYS = {
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LANGUAGE",
    "LC_ALL",
    "LC_CTYPE",
    "HOME",
    "USERPROFILE",
    "TZ",
    "DEEPTUTOR_READ_ONLY_ROOT",
    "DEEPTUTOR_OUTPUTS_DIR",
    "DEEPTUTOR_WORKSPACE_ROOT",
    "XDG_CACHE_HOME",
    "PIP_CACHE_DIR",
    "PIP_TARGET",
    "NPM_CONFIG_CACHE",
    "NPM_CONFIG_PREFIX",
    "CARGO_HOME",
    "GOPATH",
    "HF_HOME",
    "TORCH_HOME",
    "MPLCONFIGDIR",
    "PYTHONUTF8",
    "PYTHONUNBUFFERED",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONIOENCODING",
    "PYTHONSAFEPATH",
}


def build_sanitized_env(
    base: Mapping[str, str] | None = None,
    *,
    sandbox: bool = False,
    overrides: Mapping[str, str] | None = None,
    allow: tuple[str, ...] = (),
) -> dict[str, str]:
    """Keep operational settings while removing inherited credentials and loader hooks."""
    supplied = dict(os.environ if base is None else base)
    supplied.update(overrides or {})
    env = {}
    for key, value in supplied.items():
        name = key.upper()
        if (
            name.startswith(("LUCERN_VAULT_", "DEEPTUTOR_VAULT_"))
            or name in {
                "LUCERN_VAULT",
                "DEEPTUTOR_VAULT",
                "LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT",
                "DEEPTUTOR_DESKTOP_INSTANCE",
            }
            or (_PRIVATE_NAME.search(name) and name not in allow)
            or name.startswith(("LD_", "DYLD_"))
            or name in _LOADER_KEYS
            or (sandbox and name not in _SANDBOX_KEYS)
        ):
            continue
        if name in {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}:
            try:
                if urlsplit(value).username is not None:
                    continue
            except ValueError:
                continue
        if sandbox and name == "PATH":
            entries = []
            prefix = Path(sys.prefix).resolve() if sys.prefix != sys.base_prefix else None
            for raw in value.split(os.pathsep):
                if not raw or not Path(raw).is_absolute():
                    continue
                try:
                    entry = Path(raw).resolve()
                    is_environment = (entry.parent / "pyvenv.cfg").is_file()
                except (OSError, RuntimeError):
                    continue
                if (prefix and entry.is_relative_to(prefix)) or is_environment:
                    continue
                entries.append(str(entry))
            value = os.pathsep.join(entries)
        env[key] = value
    return env


def sanitized_process_options(options: dict, *, allow: tuple[str, ...] = ()) -> dict:
    """Retain Popen options and sanitize an explicit or inherited environment."""
    return {**options, "env": build_sanitized_env(options.get("env"), allow=allow)}


def include_turn_packages(env: dict[str, str], workdir: str | None) -> None:
    """Expose packages installed in this turn's own execution directory to later calls."""
    if not workdir or not env.get("PIP_TARGET"):
        return
    try:
        root = Path(workdir).resolve().parent
        packages = root / ".deeptutor" / "execution" / "python-packages"
        if (
            Path(env["PIP_TARGET"]).resolve() == packages
            and packages.resolve() == packages
            and packages.is_dir()
        ):
            env["PYTHONPATH"] = str(packages)
    except (OSError, RuntimeError):
        return
