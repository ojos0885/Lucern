"""Headless CLI commands for declarative Curriculum Packs (``lucern pack ...``)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

import typer

from deeptutor.learning.atlas.bridge_resolver import check_bridge_topology, load_pack_bridges
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.pack_manifest import (
    MasterCraftPattern,
    PackPathError,
    _check_text_safety,
    _iter_strings,
    discover_packs,
    load_pack_manifest,
    validate_manifest_license_consistency,
    validate_pack_xss_and_sanitization,
    verify_pack_sha256sums,
)
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.atlas.validator import validate_v2_atlas


def _write_json_out(json_out: Path | None, report: dict[str, Any]) -> None:
    if json_out is None:
        return
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _validate_craft_only(craft_file: Path, *, json_out: Path | None = None) -> tuple[int, dict[str, Any]]:
    gates: dict[str, dict[str, Any]] = {}
    report: dict[str, Any] = {
        "mode": "craft_only",
        "target": str(craft_file),
        "ok": False,
        "exit_code": 2,
        "gates": gates,
    }

    # Gate 2 (path safety first)
    if craft_file.is_symlink() or os.path.islink(craft_file):
        gates["integrity"] = {"passed": False, "errors": [f"Symlink craft file forbidden: {craft_file}"]}
        _write_json_out(json_out, report)
        return 2, report
    if craft_file.suffix.lower() in {".py", ".pyc", ".pyo", ".pyd", ".pyw"}:
        gates["integrity"] = {"passed": False, "errors": [f"Executable Python file forbidden: {craft_file}"]}
        _write_json_out(json_out, report)
        return 2, report
    if not craft_file.is_file():
        gates["integrity"] = {"passed": False, "errors": [f"Craft pattern file not found: {craft_file}"]}
        _write_json_out(json_out, report)
        return 2, report
    gates["integrity"] = {"passed": True, "errors": []}

    # Gate 1: Schema
    try:
        raw = json.loads(craft_file.read_text(encoding="utf-8"))
        pattern = MasterCraftPattern.model_validate(raw)
        gates["schema"] = {"passed": True, "errors": [], "pattern_id": pattern.pattern_id}
    except Exception as exc:
        gates["schema"] = {"passed": False, "errors": [str(exc)]}
        _write_json_out(json_out, report)
        return 2, report

    # Gate 3: License
    lic = pattern.license.strip()
    if not lic or any(tok in lic.upper() for tok in ("GPL", "PROPRIETARY")):
        gates["license_provenance"] = {"passed": False, "errors": [f"Disallowed craft license: {lic!r}"]}
        _write_json_out(json_out, report)
        return 2, report
    gates["license_provenance"] = {"passed": True, "errors": [], "license": lic}

    # Gate 4: XSS & Sanitization
    xss_errs: list[str] = []
    for text in _iter_strings(raw):
        xss_errs.extend(_check_text_safety(text, context=pattern.pattern_id))
    if xss_errs:
        gates["xss_sanitization"] = {"passed": False, "errors": xss_errs}
        _write_json_out(json_out, report)
        return 2, report
    gates["xss_sanitization"] = {"passed": True, "errors": []}

    # Gate 6: Socratic ladder, anti-spoiler, verifier & Kit v2 quality check
    qg_errs: list[str] = []
    prev_step = 0
    spoiler_tokens: list[str] = [
        str(pattern.verifier_contract.get(k) or "").strip()
        for k in ("sample_expected", "expected_answer", "final_answer")
        if len(str(pattern.verifier_contract.get(k) or "").strip()) >= 4
    ]
    for idx, step in enumerate(pattern.socratic_ladder, start=1):
        step_num = int(step.get("step") or step.get("level") or idx)
        if step_num < prev_step:
            qg_errs.append(f"socratic_ladder out of order at index {idx}")
        prev_step = step_num
        prompt_text = str(
            step.get("prompt_zh") or step.get("prompt_en") or step.get("hint_zh") or step.get("hint_en") or ""
        ).strip()
        if not prompt_text:
            qg_errs.append(f"socratic_ladder[{idx - 1}] has empty prompt")
        if idx == 1 and step.get("spoil_answer") is True:
            qg_errs.append("socratic_ladder[0] must not spoil answer")
        if idx == 1:
            for tok in spoiler_tokens:
                if tok in prompt_text:
                    qg_errs.append(f"socratic_ladder[0] leaks answer token {tok!r}")

    if not str(pattern.verifier_contract.get("plugin") or "").strip():
        qg_errs.append("verifier_contract missing plugin")
    if not str(pattern.verifier_contract.get("checker") or "").strip():
        qg_errs.append("verifier_contract missing checker")

    vb = pattern.visual_kit_v2_binding
    if str(vb.get("engine") or "").strip() == "html_kit_v2":
        from deeptutor.learning.atlas.html_templates import TEMPLATE_BUILDERS
        from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict

        tid = str(vb.get("template_id") or "").strip()
        if tid not in TEMPLATE_BUILDERS:
            qg_errs.append(f"Unknown Kit v2 template_id {tid!r}")
        else:
            p_errs = validate_params_strict(tid, vb.get("default_params"))
            qg_errs.extend(p_errs)

    if qg_errs:
        gates["quality_gate"] = {"passed": False, "errors": qg_errs}
        report["exit_code"] = 3
        _write_json_out(json_out, report)
        return 3, report

    gates["quality_gate"] = {"passed": True, "errors": []}
    report["ok"] = True
    report["exit_code"] = 0
    _write_json_out(json_out, report)
    return 0, report


def run_pack_validate(
    pack_dir: Optional[Path] = None,
    *,
    fast: bool = False,
    seeds: Optional[int] = None,
    craft_only: Optional[Path] = None,
    json_out: Optional[Path] = None,
) -> tuple[int, dict[str, Any]]:
    """Run all 6 fail-closed gates on a curriculum pack (or 1 craft pattern under ``--craft-only``)."""
    if craft_only is not None:
        return _validate_craft_only(craft_only, json_out=json_out)

    if pack_dir is None:
        report = {
            "mode": "pack",
            "ok": False,
            "exit_code": 2,
            "gates": {"schema": {"passed": False, "errors": ["Missing <pack_dir> argument (or pass --craft-only)"]}},
        }
        _write_json_out(json_out, report)
        return 2, report

    gates: dict[str, dict[str, Any]] = {}
    report: dict[str, Any] = {
        "mode": "pack",
        "pack_dir": str(pack_dir),
        "ok": False,
        "exit_code": 2,
        "gates": gates,
    }

    # Gate 1 & Gate 2 (path safety + manifest schema)
    try:
        manifest = load_pack_manifest(pack_dir)
        report["pack_id"] = manifest.pack_id
        report["pack_version"] = manifest.pack_version
        report["distribution_tier"] = manifest.distribution_tier
        report["license_spdx"] = manifest.license_spdx
        gates["schema"] = {"passed": True, "errors": []}
    except PackPathError as exc:
        gates["schema"] = {"passed": True, "errors": []}
        gates["integrity"] = {"passed": False, "errors": [str(exc)]}
        _write_json_out(json_out, report)
        return 2, report
    except Exception as exc:
        gates["schema"] = {"passed": False, "errors": [str(exc)]}
        _write_json_out(json_out, report)
        return 2, report

    # Gate 2: SHA-256 checksums & safe paths
    sha_res = verify_pack_sha256sums(pack_dir, manifest)
    gates["integrity"] = {
        "passed": bool(sha_res.get("ok")),
        "checked": sha_res.get("checked", 0),
        "errors": list(sha_res.get("errors") or []),
    }
    if not sha_res.get("ok"):
        _write_json_out(json_out, report)
        return 2, report

    # Gate 3: License & Provenance parity
    lic_errs = validate_manifest_license_consistency(pack_dir, manifest)
    gates["license_provenance"] = {"passed": not lic_errs, "errors": lic_errs}
    if lic_errs:
        _write_json_out(json_out, report)
        return 2, report

    # Gate 4: XSS / SVG / HTML sanitization & craft file validation
    xss_errs = validate_pack_xss_and_sanitization(pack_dir, manifest)
    gates["xss_sanitization"] = {"passed": not xss_errs, "errors": xss_errs}
    if xss_errs:
        _write_json_out(json_out, report)
        return 2, report

    # Gate 5: Bridge DAG cycle check & Atlas completeness (exit 3 on failure)
    try:
        reg = AtlasRegistry.from_pack(pack_dir, eager=True, allow_default_cn_pack=False)
        bridge_refs = load_pack_bridges(pack_dir)
        subject_universe = [s.subject_id for s in manifest.subjects]
        topo_info = check_bridge_topology(
            list(bridge_refs),
            registry=reg if reg.iter_all_kcs() else None,
            include_soft=True,
            subject_universe=subject_universe,
        )
        if not topo_info.get("ok"):
            gates["topology"] = {"passed": False, "errors": [f"Bridge DAG check failed: {topo_info}"]}
            report["exit_code"] = 3
            _write_json_out(json_out, report)
            return 3, report

        if manifest.pack_id == "cn-stem-10-v2":
            atlas_summary = validate_v2_atlas(registry=reg)
        else:
            atlas_summary = {
                "subjects": len(reg.iter_subjects()),
                "kcs": len(reg.iter_all_kcs()),
            }
        gates["topology"] = {"passed": True, "errors": [], "summary": atlas_summary, "topology": topo_info}
    except Exception as exc:
        gates["topology"] = {"passed": False, "errors": [str(exc)]}
        report["exit_code"] = 3
        _write_json_out(json_out, report)
        return 3, report

    # Gate 6: Quality Gate & seeded checks (exit 3 on failure)
    seed_count = 3 if (fast and seeds is None) else (seeds if seeds is not None else 3)
    try:
        if reg.iter_all_kcs():
            stages = (
                ("QG-1", "QG-2", "QG-3", "QG-4", "QG-5")
                if manifest.distribution_tier == "open_core"
                else ("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6")
            )
            qg_report = run_quality_gate(registry=reg, seed_count=seed_count, stages=stages)
            if not qg_report.passed:
                qg_errs = [e for st in qg_report.stages.values() for e in st.errors]
                gates["quality_gate"] = {
                    "passed": False,
                    "errors": qg_errs,
                    "report": qg_report.to_dict(),
                }
                report["exit_code"] = 3
                _write_json_out(json_out, report)
                return 3, report
            gates["quality_gate"] = {"passed": True, "errors": [], "report": qg_report.to_dict()}
        else:
            gates["quality_gate"] = {"passed": True, "errors": [], "skipped": True}
    except Exception as exc:
        gates["quality_gate"] = {"passed": False, "errors": [str(exc)]}
        report["exit_code"] = 3
        _write_json_out(json_out, report)
        return 3, report

    report["ok"] = True
    report["exit_code"] = 0
    _write_json_out(json_out, report)
    return 0, report


def run_pack_list(packs_root: Optional[Path] = None, *, as_json: bool = False) -> list[dict[str, Any]]:
    packs = discover_packs(packs_root)
    if as_json:
        typer.echo(json.dumps({"packs": packs}, ensure_ascii=False, indent=2))
    else:
        if not packs:
            typer.echo("No curriculum packs found.")
        for item in packs:
            status = "OK" if item.get("valid") else f"INVALID ({item.get('error', '')})"
            typer.echo(
                f"{item.get('pack_id')} | tier={item.get('distribution_tier', '?')} | "
                f"license={item.get('license_spdx', '?')} | subjects={item.get('subject_count', 0)} | {status}"
            )
    return packs


def execute_validate_command(
    pack_dir: Optional[Path] = None,
    *,
    fast: bool = False,
    seeds: Optional[int] = None,
    craft_only: Optional[Path] = None,
    json_out: Optional[Path] = None,
) -> None:
    code, report = run_pack_validate(
        pack_dir,
        fast=fast,
        seeds=seeds,
        craft_only=craft_only,
        json_out=json_out,
    )
    if code == 0:
        label = report.get("pack_id") or report.get("target")
        typer.echo(f"PASS [pack validate] {label}")
        return
    for gname, ginfo in report.get("gates", {}).items():
        if not ginfo.get("passed"):
            for err in ginfo.get("errors", []):
                typer.echo(f"FAIL [{gname}] {err}", err=True)
    raise typer.Exit(code=code)


def register(pack_app: typer.Typer) -> None:
    """Register ``pack list`` and ``pack validate`` onto a Typer group."""

    @pack_app.command("list")
    def list_cmd(
        packs_root: Optional[Path] = typer.Option(
            None, "--packs-root", help="Optional directory containing curriculum packs."
        ),
        json_output: bool = typer.Option(False, "--json", help="Emit JSON pack catalog."),
    ) -> None:
        """List discovered declarative curriculum packs."""
        run_pack_list(packs_root, as_json=json_output)

    @pack_app.command("validate")
    def validate_cmd(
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
        execute_validate_command(
            pack_dir,
            fast=fast,
            seeds=seeds,
            craft_only=craft_only,
            json_out=json_out,
        )


__all__ = ["execute_validate_command", "register", "run_pack_list", "run_pack_validate"]
