"""Setup diagnostics for the DeepTutor CLI."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import tempfile

from rich.table import Table
import typer

from deeptutor.services.doctor import (
    DoctorReport,
    run_diagnostics,
    run_runtime_diagnostics,
)

from .common import console


def _render_rich(report: DoctorReport) -> None:
    table = Table(title="DeepTutor setup diagnostics")
    table.add_column("Status", no_wrap=True)
    table.add_column("Check")
    table.add_column("Details")
    for check in report.checks:
        if check.status == "pass":
            status = "[green]PASS[/green]"
        elif check.status == "fail" and not check.required:
            status = "[yellow]WARN[/yellow]"
        elif check.status == "fail":
            status = "[red]FAIL[/red]"
        else:
            status = "[dim]SKIP[/dim]"
        table.add_row(status, check.label, check.detail)
    console.print(table)
    if report.ok:
        console.print("[green]Required checks passed.[/green]")
    else:
        console.print("[red]One or more required checks failed.[/red]")


def _export_bundle(target: str | None) -> Path:
    from deeptutor.services.diagnostics.bundle import (
        DiagnosticsBundleBuilder,
        DiagnosticsLimitError,
        DiagnosticsRedactionGateError,
    )
    from deeptutor.services.file_io import _atomic_replace
    from deeptutor.utils.secret_files import checked_private_path, restrict_new_file

    try:
        filename, archive = DiagnosticsBundleBuilder().export()
    except (DiagnosticsRedactionGateError, DiagnosticsLimitError) as exc:
        typer.echo(exc.code, err=True)
        raise typer.Exit(code=1) from None

    destination = checked_private_path(Path(target or filename))
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
            temporary = Path(handle.name)
            restrict_new_file(temporary)
            handle.write(archive)
            handle.flush()
            os.fsync(handle.fileno())
        _atomic_replace(temporary, checked_private_path(destination))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination


def register(app: typer.Typer) -> None:
    @app.command("doctor")
    def doctor(
        target: str | None = typer.Argument(
            None,
            help="Use 'runtime' for coordination/storage, or a ZIP output path with --bundle.",
        ),
        bundle: bool = typer.Option(False, "--bundle", help="Export a local redacted diagnostics ZIP."),
        online: bool = typer.Option(
            False,
            "--online",
            help="Send a small request to the configured model provider.",
        ),
        fmt: str = typer.Option(
            "rich",
            "--format",
            "-f",
            help="Output format: rich | json.",
        ),
    ) -> None:
        """Check whether Lucern is ready to start a session."""
        if bundle:
            if online:
                raise typer.BadParameter("--bundle collects offline diagnostics", param_hint="--online")
            typer.echo(str(_export_bundle(target)))
            return
        if fmt not in {"rich", "json"}:
            raise typer.BadParameter("must be 'rich' or 'json'", param_hint="--format")

        if target not in {None, "runtime"}:
            raise typer.BadParameter("must be 'runtime'", param_hint="target")
        report = asyncio.run(
            run_runtime_diagnostics() if target == "runtime" else run_diagnostics(online=online)
        )
        if fmt == "json":
            console.print_json(json.dumps(report.to_dict()))
        else:
            _render_rich(report)
        if not report.ok:
            raise typer.Exit(code=1)


__all__ = ["register"]
