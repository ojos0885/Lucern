"""Adapt the immersive reader's locator and formatting contract to its linked IR copy."""

from dataclasses import dataclass

from deeptutor.multi_user.learning_access import assigned_reading_material_ids
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.document_primitives import (
    RetrievalScope,
    doc_outline,
    read_source,
    scoped_documents,
)


@dataclass(slots=True)
class ReadingDocument:
    hub: DocumentHub
    scope: RetrievalScope
    doc: str
    docs: dict

    def read(self, locators, *, max_chars):
        rows = []
        for loc in locators:
            source = read_source(self.hub, self.docs, self.doc, loc, full_page=True)
            if source is None:
                return rows, True
            body = source["evidence_text"]
            if len(body) > max_chars:
                if max_chars > 0:
                    rows.append((loc, body[:max_chars]))
                return rows, True
            rows.append((loc, body))
            max_chars -= len(body)
        return rows, False

    def outline(self):
        nodes = doc_outline(self.hub, self.scope, self.doc)
        parents = {n["node_id"]: n["parent_id"] for n in nodes}

        def depth(node):
            steps = 1
            parent = node["parent_id"]
            while parent in parents and steps <= len(parents):
                steps += 1
                parent = parents[parent]
            return steps

        return [
            OutlineEntry(locator=n["start_page"], title=n["title"], level=depth(n)) for n in nodes
        ]


def linked_reading(store, material_id):
    if not getattr(store, "root", None):
        return None
    hub = DocumentHub.for_reading(store.root)
    if not hub.db_path.is_file():
        return None
    grant = assigned_reading_material_ids()
    scope = RetrievalScope(
        frozenset({material_id}),
        None if grant is None else frozenset(grant),
        collection_kind="reading",
    )
    docs = scoped_documents(hub, scope)
    if not docs:
        with hub.connect(read_only=True) as con:
            if con.execute(
                "SELECT 1 FROM collection_documents WHERE collection_kind='reading' AND collection_id=?",
                (material_id,),
            ).fetchone():
                raise PermissionError("This reading material is outside the current grants.")
        return None
    return ReadingDocument(hub, scope, next(iter(docs)), docs)
