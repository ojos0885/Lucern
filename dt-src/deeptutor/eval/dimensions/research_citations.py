from __future__ import annotations


def evaluate(case):
    data = case.inputs
    if case.task == "source_attribution":
        from deeptutor.eval._legacy_citation_compat import reference_rows

        rows = reference_rows(data["report"], data["citations"])
        return [[row["citation_id"], row["status"]] for row in rows]
    if case.task == "bibliography":
        from deeptutor.utils.bibtex_converter import bibtex_to_markdown

        rendered = bibtex_to_markdown(data["bibtex"])
        return [title for title in data["titles"] if title.casefold() in rendered.casefold()]
    if case.task == "hedging":
        from deeptutor.eval._legacy_citation_compat import check_academic_hedging

        result = check_academic_hedging(data["draft"], language=data["language"])
        return bool(result["findings_count"])
    raise ValueError(f"Unknown research task {case.task}")
