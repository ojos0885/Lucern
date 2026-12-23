"""Exercise native retrieval from a clean installation of the release wheels."""

import asyncio
from contextlib import ExitStack
from importlib.metadata import distribution, distributions
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from reportlab.pdfgen.canvas import Canvas

from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from deeptutor.services.rag.source_pages import prepare_page_fts, search_page_fts
from deeptutor.services.storage.sqlite_conn import close_thread_local_connections


def check_installed_cli(root):
    scripts = {
        e.name for e in distribution("deeptutor").entry_points if e.group == "console_scripts"
    }
    assert {"deeptutor", "lucern"} <= scripts
    executable = shutil.which("lucern", path=str(Path(sys.executable).parent))
    assert executable
    data = root / "student-library"
    env = {
        **os.environ,
        "DEEPTUTOR_HOME": "",
        "DEEPTUTOR_DATA_DIR": str(data),
        "DEEPTUTOR_USER_DIR": str(data / "user"),
        "PYTHONPATH": "",
    }
    kb = data / "knowledge_bases" / "science"
    notes = kb.parent / "notes"
    (kb / "raw").mkdir(parents=True)
    (notes / "raw").mkdir(parents=True)
    # Only the PDF has numbered physical pages. Its second page is a
    # negative control for a lookup scoped to the first.
    pdf = Canvas(str(kb / "raw" / "lesson.pdf"), pagesize=(595, 842))
    pdf.drawString(72, 770, "A pendulum swings under gravity.")
    pdf.showPage()
    pdf.drawString(72, 770, "A gyroscope can maintain its orientation.")
    pdf.save()
    (notes / "raw" / "lesson.md").write_text("A pendulum swings under gravity.", encoding="utf-8")
    (kb.parent / "kb_config.json").write_text(
        json.dumps(
            {
                "knowledge_bases": {
                    name: {"path": name, "rag_provider": "pageindex-oss"}
                    for name in ("science", "notes")
                }
            }
        ),
        encoding="utf-8",
    )

    def run(*args):
        return subprocess.run(
            [executable, *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=90,
        ).stdout

    entries = json.loads(run("kb", "list", "--format", "json"))
    assert sorted(entry["name"] for entry in entries) == ["notes", "science"]
    for _ in range(2):
        run("migrate-doc-ir")
        for directory in (kb, notes):
            receipt = json.loads((directory / "doc-ir-index.json").read_text(encoding="utf-8"))
            assert receipt["ready"] and len(receipt["documents"]) == 1

    evidence = json.loads(run("kb", "search", "science", "Read page 1", "--format", "json"))
    assert evidence["provider"] == "document_ir"
    assert evidence["sources"][0]["locator"] == 1
    assert "pendulum" in evidence["sources"][0]["evidence_text"]
    assert evidence["sources"][0]["physical_page"] == 1
    assert all(
        src["locator"] == 1 and "gyroscope" not in src["evidence_text"]
        for src in evidence["sources"]
    )
    second = json.loads(run("kb", "search", "science", "Read page 2", "--format", "json"))
    assert second["sources"][0]["physical_page"] == 2
    assert "gyroscope" in second["sources"][0]["evidence_text"]

    section = json.loads(run("kb", "search", "notes", "pendulum", "--format", "json"))
    assert section["provider"] == "document_ir"
    hit = section["sources"][0]
    assert hit["locator_kind"] == "section" and hit["locator"] == 1
    assert "pendulum" in hit["evidence_text"] and hit.get("physical_page") is None
    unpaged = json.loads(run("kb", "search", "notes", "Read page 1", "--format", "json"))
    assert unpaged["provider"] == "document_ir" and not unpaged["sources"]


def check_installed_server():
    from fastapi.testclient import TestClient

    from deeptutor.api.main import app
    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.modules.catalog import module_enabled
    from deeptutor.services.path_service import get_path_service

    assert module_enabled("knowledge") and module_enabled("server")
    assert not module_enabled("reading")
    directory = get_path_service().get_knowledge_bases_root()
    (directory / "wheel-science" / "raw").mkdir(parents=True, exist_ok=True)
    KnowledgeBaseManager(base_dir=directory).register_knowledge_base("wheel-science")
    # Distinguish a missing route from a mounted handler or middleware
    # returning 404 without publishing any request, header or response body.
    observed = {}

    async def installed(scope, receive, send):
        await app(scope, receive, send)
        if scope["type"] == "http":
            observed["endpoint"] = getattr(scope.get("endpoint"), "__name__", None)
            observed["route"] = getattr(scope.get("route"), "path", None)

    with TestClient(installed, base_url="http://127.0.0.1:8000") as client:
        libraries = client.get("/api/knowledge-bases")
        if libraries.status_code != 200:
            from starlette.routing import NoMatchFound

            try:
                observed["registered"] = str(app.url_path_for("list_knowledge_bases"))
            except NoMatchFound:
                observed["registered"] = False
            raise AssertionError(f"Knowledge listing returned {libraries.status_code}: {observed}")
        libraries.raise_for_status()
        assert "wheel-science" in libraries.text
        assert client.get("/api/reading/materials").status_code == 404


def main():
    retired = {
        "bm25s",
        "faiss-cpu",
        "llama-index",
        "llama-index-core",
        "llama-index-retrievers-bm25",
        "llama-index-vector-stores-faiss",
        "sentence-transformers",
        "torch",
    }
    installed = {d.metadata["Name"].lower().replace("_", "-") for d in distributions()}
    assert not (installed & retired), sorted(installed & retired)
    with TemporaryDirectory() as temporary, ExitStack() as cleanup:
        root = Path(temporary)
        cleanup.callback(close_thread_local_connections, root)
        check_installed_cli(root)
        kb = root / "course"
        (kb / "raw").mkdir(parents=True)
        material = kb / "raw" / "lesson.pdf"
        pdf = Canvas(str(material), pagesize=(595, 842))
        pdf.drawString(72, 770, "A pendulum swings under gravity.")
        pdf.save()
        hub = DocumentHub(root / "account")
        doc_id = hub.register(material)
        hub.attach(doc_id, "kb", "course")
        fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
        fts.replace_chunks(
            kb_id="course",
            doc_id=doc_id,
            revision="1",
            chunks=((c["chunk_id"], c["locator"], c["text"]) for c in hub.iter_chunks(doc_id)),
        )
        scope = RetrievalScope(frozenset({"course"}), frozenset({doc_id}), mode_hint="lexical")
        router = DocumentRetrievalRouter(hub, fts)
        answer = asyncio.run(router.retrieve(scope, "pendulum", TurnRetrievalBudget()))
        assert answer.sources and "pendulum" in answer.sources[0]["evidence_text"]
        assert answer.sources[0]["locator"] == 1
        index = prepare_page_fts(kb, kb / "version-1", ["lesson.pdf"], build=True)
        rows = search_page_fts(index, "pendulum", allowed_keys={"lesson.pdf"})
        assert rows and rows[0]["page_index"] == 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--server"]:
        check_installed_server()
    else:
        main()
