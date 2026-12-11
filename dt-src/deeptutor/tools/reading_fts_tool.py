"""Full-text search tool over assigned reading materials."""

from __future__ import annotations

import asyncio

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult


class ReadingFtsSearchTool(BaseTool):
    """Retrieve passages from the current workspace under the caller's reading grants."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="reading_fts_search",
            description="Look up passages in assigned reading materials.",
            parameters=[
                ToolParameter(name="query", type="string", description="Terms to look up.")
            ],
        )

    async def execute(self, **kwargs) -> ToolResult:
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex
        from deeptutor.reading.fts_schema import database_path
        from deeptutor.reading.store import ReadingStore

        query = str(kwargs.get("query") or "").strip()[:1000]
        store = ReadingStore()
        path = database_path(store.root / FTS_DB_FILENAME, read_only=True)
        allowed = assigned_reading_material_ids()

        def lookup():
            if not query or allowed == set() or not path.is_file():
                return []
            index = ReadingFtsIndex(path, read_only=True)
            return [
                row
                for row in index.search_units_fts(
                    query=query, allowed_material_ids=allowed, limit=8
                )
                if store.exists(row["material_id"])
            ]

        hits = await asyncio.to_thread(lookup)
        sources = [
            {
                "type": "reading",
                "source": row["material_title"],
                "material_id": row["material_id"],
                "page": row["locator"],
                "content": row["snippet"],
            }
            for row in hits
        ]
        return ToolResult(
            content="\n".join(f"{s['source']} · p.{s['page']}: {s['content']}" for s in sources)
            or "No matching passage in the assigned reading library.",
            sources=sources,
            metadata={"sources": sources},
        )
