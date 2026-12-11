"""CLI entry point for the standalone ``deeptutor-cli`` package."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
import sys
from typing import Optional

import typer

from deeptutor.utils.secrets_vault import SecretUnavailable, bootstrap_from_stdin, get_vault

# Command registration imports settings and auth. Consume the managed pipe before those imports.
bootstrap_from_stdin()

from deeptutor.logging import configure_logging
from deeptutor.modules.catalog import manifests, module_enabled
from deeptutor.runtime.mode import RunMode, set_mode

from .chat import register as register_chat
from .common import build_turn_request, console, maybe_run
from .config_cmd import register as register_config
from .doctor import register as register_doctor
from .init_cmd import register as register_init
from .local_skills import register as register_skill
from .module import register as register_module
from .session_cmd import register as register_session
from .workspace_cmd import register as register_workspace

set_mode(RunMode.CLI)
configure_logging(console_stream=sys.stderr)

app = typer.Typer(
    name="lucern",
    help="Lucern CLI – agent-first interface for study capabilities, tools, and knowledge.",
    no_args_is_help=True,
    add_completion=False,
)

chat_app = typer.Typer(help="Interactive chat REPL.")
skill_app = typer.Typer(help="List and remove local study playbooks.")
config_app = typer.Typer(help="Inspect and apply configuration.")
session_app = typer.Typer(help="Manage shared sessions.")
workspace_app = typer.Typer(help="Manage the user content workspace.")

app.add_typer(chat_app, name="chat")
app.add_typer(skill_app, name="skill")
app.add_typer(skill_app, name="skills")  # alias: `deeptutor skills …`
app.add_typer(config_app, name="config")
app.add_typer(session_app, name="session")
app.add_typer(workspace_app, name="workspace")

register_chat(chat_app)
register_skill(skill_app)
register_config(config_app)
register_session(session_app)
register_workspace(workspace_app)
for owner, module in manifests().items():
    if not module_enabled(owner):
        continue
    for command in module["commands"]:
        group = typer.Typer(help=command["help"])
        module_path, attribute = command["register"].split(":", 1)
        getattr(import_module(module_path), attribute)(group)
        app.add_typer(group, name=command["name"])

register_doctor(app)
register_init(app)
module_app = typer.Typer(help="Install, remove and inspect optional modules.")
app.add_typer(module_app, name="module")
register_module(module_app)


def _register_lazy_subcommand(parent_app: typer.Typer, *, name: str, help_text: str) -> None:
    """Register ``lucern pack ...`` without eagerly importing Atlas/Pydantic/FastAPI at CLI startup."""
    lazy_app = typer.Typer(name=name, help=help_text, no_args_is_help=True)

    @lazy_app.command("list")
    def _pack_list(
        packs_root: Optional[Path] = typer.Option(
            None, "--packs-root", help="Optional directory containing curriculum packs."
        ),
        json_output: bool = typer.Option(False, "--json", help="Emit JSON pack catalog."),
    ) -> None:
        """List discovered declarative curriculum packs."""
        from .pack_cmd import run_pack_list

        run_pack_list(packs_root, as_json=json_output)

    @lazy_app.command("validate")
    def _pack_validate(
        pack_dir: Optional[Path] = typer.Argument(
            None, help="Path to a curriculum pack directory containing pack.manifest.json."
        ),
        fast: bool = typer.Option(False, "--fast", help="Run fast 3-seed quality gate."),
        seeds: Optional[int] = typer.Option(None, "--seeds", min=1, help="Number of QG seeds."),
        craft_only: Optional[Path] = typer.Option(
            None, "--craft-only", help="Validate a single master_craft_pattern JSON file."
        ),
        json_out: Optional[Path] = typer.Option(
            None, "--json-out", help="Optional path to write structured JSON validation report."
        ),
    ) -> None:
        """Validate a curriculum pack or craft pattern through 6 fail-closed gates."""
        from .pack_cmd import execute_validate_command

        execute_validate_command(
            pack_dir,
            fast=fast,
            seeds=seeds,
            craft_only=craft_only,
            json_out=json_out,
        )

    parent_app.add_typer(lazy_app, name=name)


_register_lazy_subcommand(
    app,
    name="pack",
    help_text="List and validate declarative curriculum packs (headless, zero server/vault startup).",
)


@app.callback()
def vault_options(
    ctx: typer.Context,
    unlock_vault: bool = typer.Option(
        False, "--unlock-vault", help="Unlock the local credential vault for this command."
    ),
) -> None:
    if unlock_vault:
        try:
            get_vault().unlock_interactively(create=True)
        except SecretUnavailable as exc:
            raise typer.BadParameter(str(exc), param_hint="--unlock-vault") from None
        ctx.meta["vault_unlocked"] = True


@app.command("migrate-doc-ir")
def migrate_doc_ir():
    """Register legacy Reading materials and local KB files in this owner's document catalog."""
    import asyncio

    if not module_enabled("knowledge"):
        raise typer.BadParameter("Enable the knowledge module to migrate local documents.")
    from deeptutor.services.doc_hub.ingest import ingest_kb_sources
    from deeptutor.services.path_service import get_path_service
    from deeptutor.utils.file_types import FileTypeRouter

    counts = {}
    if module_enabled("reading"):
        from deeptutor.reading.store import ReadingStore
        from deeptutor.services.doc_hub.catalog import DocumentHub
        from deeptutor.services.doc_hub.ingest import migrate_reading

        reading = ReadingStore()
        counts = migrate_reading(reading, DocumentHub.for_reading(reading.root))
    kbs = get_path_service().get_knowledge_bases_root()
    migrated = 0
    if kbs.is_dir():
        for kb in sorted(kbs.iterdir()):
            if not kb.is_dir() or kb.is_symlink() or not (kb / "raw").is_dir():
                continue
            files = FileTypeRouter.collect_supported_files(kb / "raw", recursive=True)
            if asyncio.run(ingest_kb_sources(kb, files, replace=True)):
                migrated += 1
    console.print({**counts, "knowledge_bases": migrated})


@app.command("run")
def run_capability(
    capability: str = typer.Argument(
        ...,
        help=(
            "Capability name (e.g. chat, deep_solve, deep_question, "
            "deep_research, visualize, math_animator, mastery_path)."
        ),
    ),
    message: str = typer.Argument(..., help="Message to send."),
    session: str | None = typer.Option(None, "--session", help="Existing session id."),
    workspace: str | None = typer.Option(
        None, "--workspace", help="Registered workspace id; omit for default."
    ),
    tool: list[str] = typer.Option([], "--tool", "-t", help="Enabled tool(s)."),
    kb: list[str] = typer.Option([], "--kb", help="Knowledge base name."),
    notebook_ref: list[str] = typer.Option([], "--notebook-ref", help="Notebook references."),
    history_ref: list[str] = typer.Option([], "--history-ref", help="Referenced session ids."),
    language: str = typer.Option("en", "--language", "-l", help="Response language."),
    config: list[str] = typer.Option([], "--config", help="Capability config key=value."),
    config_json: str | None = typer.Option(
        None, "--config-json", help="Capability config as JSON."
    ),
    fmt: str = typer.Option("rich", "--format", "-f", help="Output format: rich | json."),
) -> None:
    """Run any capability in a single turn (agent-first entry point)."""
    from deeptutor.app import DeepTutorApp

    from .common import run_turn_and_render

    request = build_turn_request(
        content=message,
        capability=capability,
        session_id=session,
        tools=tool,
        knowledge_bases=kb,
        language=language,
        config_items=config,
        config_json=config_json,
        notebook_refs=notebook_ref,
        history_refs=history_ref,
    )
    client = DeepTutorApp(workspace_id=workspace) if workspace is not None else DeepTutorApp()
    maybe_run(run_turn_and_render(app=client, request=request, fmt=fmt))


@app.command()
def start(
    home: Path | None = typer.Option(None, "--home", help="Runtime workspace root."),
    dev: bool = typer.Option(
        False,
        "--dev",
        help="Use the Next.js development server for frontend work.",
    ),
    detach: bool = typer.Option(
        False,
        "--detach",
        help="Run outside the current console; stop later with `deeptutor stop`.",
    ),
    open_browser: bool = typer.Option(
        True,
        "--open-browser/--no-browser",
        help="Open the frontend automatically after startup.",
    ),
    lan: bool = typer.Option(
        False,
        "--lan",
        help="Listen on 0.0.0.0 for paired LAN/iPad companion access (requires device pairing token).",
    ),
    host: str | None = typer.Option(
        None,
        "--host",
        help="Explicit bind address override (defaults to 127.0.0.1 on bare metal, 0.0.0.0 in containers).",
    ),
) -> None:
    """Launch backend + frontend together. Source installs default to production."""
    from deeptutor.modules.catalog import require_module

    require_module("server")
    require_module("web")
    from deeptutor.runtime.launcher import start as start_web

    extra_kwargs: dict[str, object] = {}
    if lan:
        extra_kwargs["lan"] = True
    if host is not None:
        extra_kwargs["host"] = host
    start_web(home=home, dev=dev, detach=detach, open_browser=open_browser, **extra_kwargs)


@app.command()
def stop(
    home: Path | None = typer.Option(None, "--home", help="Runtime workspace root."),
) -> None:
    """Stop a Lucern launcher started with ``--detach``."""
    from deeptutor.runtime.launcher import stop as stop_web

    if not stop_web(home=home):
        raise typer.Exit(code=1)


@app.command()
def serve(
    ctx: typer.Context,
    host: str | None = typer.Option(
        None,
        help="Bind address (defaults to 127.0.0.1 on bare metal, 0.0.0.0 in containers).",
    ),
    port: int | None = typer.Option(None, help="Port number."),
    reload: bool = typer.Option(False, help="Enable auto-reload for development."),
) -> None:
    """Start the Lucern API server."""
    import asyncio
    import sys

    from deeptutor.modules.catalog import require_module
    from deeptutor.runtime.network import (
        is_loopback_hostname,
        is_running_in_container,
        resolve_default_bind_host,
    )

    require_module("server")
    set_mode(RunMode.SERVER)
    resolved_host = resolve_default_bind_host(host)
    if port is None:
        from deeptutor.services.setup import get_backend_port

        port = get_backend_port()

    if not is_loopback_hostname(resolved_host) and not is_running_in_container():
        console.print(
            "[bold yellow]Security notice:[/] Binding to non-loopback address "
            f"[bold]{resolved_host}[/]. Non-loopback LAN callers must pair via "
            "`/api/lan-pairing` or enable multi-user authentication."
        )

    # Windows: uvicorn defaults to SelectorEventLoop which does not support
    # asyncio.create_subprocess_exec.  Switch to ProactorEventLoop so that
    # child-process APIs (used by Math Animator renderer, etc.) work correctly.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    try:
        import uvicorn
    except ImportError:
        console.print(
            "[bold red]Error:[/] API server dependencies not installed.\n"
            "Run: deeptutor module install server"
        )
        raise typer.Exit(code=1)

    from deeptutor.services.config import (
        HTTP_KEEP_ALIVE_TIMEOUT,
        get_ws_max_size,
        load_system_settings,
    )

    if bootstrap_from_stdin() or ctx.meta.get("vault_unlocked"):
        reload = False
        backend_workers = 1
    else:
        backend_workers = max(1, int(load_system_settings().get("backend_workers") or 1))
    if reload and backend_workers > 1:
        console.print("[bold red]Error:[/] --reload cannot be used when backend_workers > 1.")
        raise typer.Exit(code=2)

    # ws_max_size tracks the configured chat-attachment total so base64
    # uploads fit in one WS frame (uvicorn defaults to 16MB).
    uvicorn.run(
        "deeptutor.api.main:app",
        host=resolved_host,
        port=port,
        reload=reload,
        workers=backend_workers,
        reload_excludes=["web/*", "data/*"] if reload else None,
        # Keep request.client tied to the actual peer; XFF is client-controlled
        # unless the deployment explicitly provides a trusted proxy.
        proxy_headers=False,
        ws_max_size=get_ws_max_size(),
        timeout_keep_alive=HTTP_KEEP_ALIVE_TIMEOUT,
        timeout_graceful_shutdown=1,
    )


def main() -> None:
    # Piped or redirected output on Windows uses the ANSI code page, and a
    # character outside it (an emoji in a model reply, CJK text on cp1252)
    # raised UnicodeEncodeError and aborted the command with exit code 1.
    # Replace such characters instead, as `deeptutor start` already does (#702).
    from deeptutor.utils.console_encoding import relax_console_encoding

    relax_console_encoding()
    app()


if __name__ == "__main__":
    main()
