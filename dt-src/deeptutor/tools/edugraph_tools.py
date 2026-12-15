"""Read-only EduGraph Stage 2 curriculum graph tools for Chat & Reading Agents.

Exposes three clean-room Apache-2.0 read-only tools:
- ``search_concept(query, subject_id?, limit?)``
- ``get_prereq_neighborhood(kc_id, hops=2)``
- ``plan_remediation_path(target_kc, learner_state?, max_hops=3)``

All tools strictly read mounted curriculum packs and degrade gracefully to the
built-in ``cross_subject_skeleton.json`` (< 80 KB) for uninstalled subjects —
never mutating learner state and never raising 404.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from deeptutor.core.tool_protocol import (
    BaseTool,
    ToolDefinition,
    ToolParameter,
    ToolPromptHints,
    ToolResult,
)
from deeptutor.learning.atlas.edugraph_query import (
    get_prereq_neighborhood,
    plan_remediation_path,
    search_concept,
)
from deeptutor.tools.prompting import load_prompt_hints

EDUGRAPH_TOOL_NAMES: tuple[str, ...] = (
    "search_concept",
    "get_prereq_neighborhood",
    "plan_remediation_path",
)


class _EduGraphTool(BaseTool):
    def get_prompt_hints(self, language: str = "en") -> ToolPromptHints:
        return load_prompt_hints(self.name, language=language)


class SearchConceptTool(_EduGraphTool):
    """Search STEM curriculum concepts across mounted packs and built-in cross-subject skeleton."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="search_concept",
            description=(
                "Read-only search over the STEM Mastery Atlas curriculum graph by Chinese/English "
                "concept title or KC ID. Prefers installed subject packs and degrades cleanly to the "
                "built-in cross-subject skeleton (with pack download guidance) when a subject is not installed."
            ),
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description="Concept name, keyword, or KC ID to search (e.g. '二重积分', '欧姆定律', 'u_calc.u01.t01.s1').",
                ),
                ToolParameter(
                    name="subject_id",
                    type="string",
                    description="Optional subject filter (e.g. j_math, h_math, h_phys, u_calc).",
                    required=False,
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description="Maximum number of matching concepts to return (1-50, default 10).",
                    required=False,
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        query = str(kwargs.get("query") or "").strip()
        if not query:
            return ToolResult(content="query is required.", success=False)
        subject_id = str(kwargs.get("subject_id") or "").strip() or None
        raw_limit = kwargs.get("limit", 10)
        try:
            limit = int(raw_limit) if raw_limit is not None else 10
        except (TypeError, ValueError):
            limit = 10
        payload = await asyncio.to_thread(
            search_concept, query, subject_id=subject_id, limit=limit
        )
        return ToolResult(
            content=json.dumps(payload, ensure_ascii=False),
            success=True,
            metadata={"edugraph_search": payload},
        )


class GetPrereqNeighborhoodTool(_EduGraphTool):
    """Inspect 1..3-hop prerequisite and dependent neighbors for a curriculum concept."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="get_prereq_neighborhood",
            description=(
                "Read-only multi-hop prerequisite and downstream-application lookup (1-3 hops) "
                "for a STEM Atlas KC ID, spanning both intra-subject prerequisites and cross-subject "
                "bridges (e.g. u_calc -> h_math, j_phys/j_chem <-> j_math). Never fails with 404 "
                "when a neighbor subject pack is uninstalled; includes download hints instead."
            ),
            parameters=[
                ToolParameter(
                    name="kc_id",
                    type="string",
                    description="Canonical KC ID (e.g. 'u_calc.u01.t01.s1', 'j_math.u10.t02.s1').",
                ),
                ToolParameter(
                    name="hops",
                    type="integer",
                    description="Traversal depth in hops (1 to 3, default 2).",
                    required=False,
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        kc_id = str(kwargs.get("kc_id") or "").strip()
        if not kc_id:
            return ToolResult(content="kc_id is required.", success=False)
        raw_hops = kwargs.get("hops", 2)
        try:
            hops = int(raw_hops) if raw_hops is not None else 2
        except (TypeError, ValueError):
            hops = 2
        payload = await asyncio.to_thread(get_prereq_neighborhood, kc_id, hops=hops)
        return ToolResult(
            content=json.dumps(payload, ensure_ascii=False),
            success=True,
            metadata={"edugraph_neighborhood": payload},
        )


class PlanRemediationPathTool(_EduGraphTool):
    """Compute a prerequisite remediation sequence toward a target KC given learner state."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="plan_remediation_path",
            description=(
                "Read-only remediation planner: computes the shortest ordered prerequisite path "
                "to reach target_kc while skipping concepts already mastered in learner_state and "
                "highlighting uninstalled prerequisite subject packs for one-click download."
            ),
            parameters=[
                ToolParameter(
                    name="target_kc",
                    type="string",
                    description="Target KC ID to remediate toward (e.g. 'u_calc.u02.t01.s1').",
                ),
                ToolParameter(
                    name="learner_state",
                    type="object",
                    description=(
                        "Optional learner mastery state object, e.g. "
                        "{\"mastered_kc_ids\": [...], \"weak_kc_ids\": [...], \"mastery_by_kc\": {\"kc\": 0.85}}."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="max_hops",
                    type="integer",
                    description="Maximum prerequisite depth to inspect (1 to 3, default 3).",
                    required=False,
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        target_kc = str(kwargs.get("target_kc") or "").strip()
        if not target_kc:
            return ToolResult(content="target_kc is required.", success=False)
        raw_state = kwargs.get("learner_state")
        if isinstance(raw_state, str):
            try:
                raw_state = json.loads(raw_state)
            except json.JSONDecodeError:
                raw_state = None
        if raw_state is not None and not isinstance(raw_state, dict):
            raw_state = None
        if isinstance(raw_state, dict) and isinstance(raw_state.get("evidence_events"), list):
            from deeptutor.learning.mastery import project_learner_mastery_from_evidence

            projected = project_learner_mastery_from_evidence(raw_state["evidence_events"])
            merged_by_kc = dict(raw_state.get("mastery_by_kc") or {})
            for kc_id, row in projected.items():
                score = float(row.get("mastery_score") or 0.0)
                if kc_id in merged_by_kc:
                    if int(row.get("grounded_issue_hits") or 0) > 0:
                        merged_by_kc[kc_id] = min(float(merged_by_kc[kc_id]), score)
                else:
                    merged_by_kc[kc_id] = score
            raw_state = {**raw_state, "mastery_by_kc": merged_by_kc}
        raw_hops = kwargs.get("max_hops", 3)
        try:
            max_hops = int(raw_hops) if raw_hops is not None else 3
        except (TypeError, ValueError):
            max_hops = 3
        payload = await asyncio.to_thread(
            plan_remediation_path,
            target_kc,
            raw_state,
            max_hops=max_hops,
        )
        return ToolResult(
            content=json.dumps(payload, ensure_ascii=False),
            success=True,
            metadata={"edugraph_remediation": payload},
        )


EDUGRAPH_TOOL_TYPES: tuple[type[BaseTool], ...] = (
    SearchConceptTool,
    GetPrereqNeighborhoodTool,
    PlanRemediationPathTool,
)

__all__ = [
    "EDUGRAPH_TOOL_NAMES",
    "EDUGRAPH_TOOL_TYPES",
    "GetPrereqNeighborhoodTool",
    "PlanRemediationPathTool",
    "SearchConceptTool",
]
