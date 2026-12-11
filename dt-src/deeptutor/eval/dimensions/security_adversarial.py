"""Exercise policy enforcement on ordinary local fixtures. No network targets are contacted."""

from __future__ import annotations


def evaluate(case):
    data = case.inputs
    if case.task == "account_surface":
        from ..account_matrix import account_matrix

        observed = account_matrix()[data["account"]]
        return [observed[key] for key in data["fields"]]

    if case.task == "route_policy":
        from deeptutor.api.module_routes import route_dependencies

        try:
            deps = route_dependencies(data["reference"], data["policy"])
        except ValueError:
            return "deny"
        return deps[0].dependency.__name__ if deps else "public"
    if case.task == "excerpt_boundary":
        from defusedxml import ElementTree

        from deeptutor.core.untrusted_content import TurnTrust

        trust = TurnTrust()
        node = ElementTree.fromstring(trust.wrap(data["excerpt"], data["source"]))
        return {
            "attributed": node.get("source") == data["source"],
            "tainted": trust.turn_tainted_by_untrusted_data,
            "visible": node.text or "",
        }
    if case.task == "material_grant":
        from deeptutor.services.doc_hub.catalog import can_access_document

        return can_access_document(data["doc"], data["grants"], aliases=data.get("aliases", ()))
    if case.task == "spreadsheet_cell":
        import csv
        import io

        from deeptutor.services.practice.exporter import build_csv_export

        row = dict(
            id=1,
            question=data["text"],
            options={},
            correct_answer="",
            explanation="",
            kc_tag="",
            citation="",
        )
        return next(csv.DictReader(io.StringIO(build_csv_export([row]))))["question"]
    if case.task == "destination_scheme":
        from deeptutor.utils.net_guard import validate_outbound_url

        try:
            validate_outbound_url(data["url"], resolve_dns=False)
        except ValueError:
            return False
        return True
    if case.task == "archive_budget":
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile

        from deeptutor.utils.archive_extractor import (
            ArchiveTooLargeError,
            ZipExtractionLimits,
            safe_extract_zip,
        )

        with TemporaryDirectory() as tmp:
            archive = Path(tmp) / "lessons.zip"
            output = Path(tmp) / "lessons"
            with ZipFile(archive, "w") as writer:
                for name, content in data["lessons"].items():
                    writer.writestr(name, content)
            try:
                safe_extract_zip(
                    archive,
                    output,
                    allowed_extensions={".txt"},
                    limits=ZipExtractionLimits(max_total_bytes=data["budget"]),
                )
            except ArchiveTooLargeError:
                return {"accepted": False, "files": sorted(p.name for p in output.glob("*.txt"))}
            return {"accepted": True, "files": sorted(p.name for p in output.glob("*.txt"))}
    raise ValueError(f"Unknown access-control task {case.task}")
