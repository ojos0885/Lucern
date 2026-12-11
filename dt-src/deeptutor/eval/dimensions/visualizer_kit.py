"""Deterministic Tier A evaluation dimension for Visualizer Kit v2."""

from __future__ import annotations

from deeptutor.agents.visualize.utils import (
    audit_visualization_payload,
    build_fallback_html,
    validate_and_audit_visualization,
)


def evaluate(case):
    data = case.inputs
    task = case.task

    if task == "katex_lt_audit":
        report = audit_visualization_payload(
            data["html"],
            "html",
            attempt=int(data.get("attempt", 1)),
        )
        return {
            "ok": report.ok,
            "has_lt_error": any(
                "will be parsed as an HTML tag" in err for err in report.hard_errors
            ),
            "auto_repaired": report.auto_repaired,
        }

    if task == "katex_lt_repair":
        report = validate_and_audit_visualization(
            "html",
            data["html"],
            attempt=int(data.get("attempt", 2)),
        )
        return {
            "ok": report.ok,
            "auto_repaired": report.auto_repaired,
            "escaped": data["needle"] in report.normalized_payload,
        }

    if task == "html_structure_refs":
        report = audit_visualization_payload(data["html"], "html", attempt=1)
        return {
            "ok": report.ok,
            "error_count": len(report.hard_errors),
        }

    if task == "svg_dark_legibility":
        report = audit_visualization_payload(
            data["svg"],
            data.get("render_type", "svg"),
            attempt=1,
        )
        return {
            "ok": report.ok,
            "has_warning": bool(report.soft_warnings),
        }

    if task == "anti_slop_tiers":
        report = validate_and_audit_visualization(
            "html",
            data["html"],
            attempt=int(data.get("attempt", 1)),
        )
        return {
            "ok": report.ok,
            "warning_count": len(report.soft_warnings),
        }

    if task == "fallback_xss":
        rendered = build_fallback_html(
            title=data["title"],
            summary=data.get("summary", ""),
            note=data.get("note", ""),
        )
        return {
            "escaped": data["forbidden"] not in rendered
            and data["expected_escaped"] in rendered,
            "has_register": 'data-register="paper"' in rendered,
            "no_roboto": "Roboto" not in rendered,
        }

    raise ValueError(f"Unknown visualizer_kit task {task}")
