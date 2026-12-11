"""Native chat tools emitting reload-safe, idempotent study plan & mastery course proposal cards (R73 P1-1)."""

from __future__ import annotations

from typing import Any

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult
from deeptutor.services.learning.proposal_store import get_proposal_store, proposal_owner_and_workspace


class ProposeStudyPlanTool(BaseTool):
    """Propose a concrete multi-phase study plan card that the learner can apply in 1 click."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="propose_study_plan",
            description=(
                "Present an interactive Study Plan proposal card with phases/milestones and a 1-click "
                "Apply button that creates the learner's study path and mission in TARN. Use after "
                "clarifying the learner's goal/timeframe (never silently mutate their curriculum without consent)."
            ),
            parameters=[
                ToolParameter(name="title", type="string", description="Concise plan title (e.g. '考研数学一 12 周上岸计划').", required=True),
                ToolParameter(name="summary", type="string", description="1-2 sentence overview of focus and pace.", required=False),
                ToolParameter(name="duration", type="string", description="Target horizon (e.g. '8 weeks', '90 days').", required=False),
                ToolParameter(name="goal", type="string", description="Concrete target outcome.", required=False),
                ToolParameter(
                    name="steps",
                    type="array",
                    description="List of phase objects: [{title, timeframe?, tasks: [string]}].",
                    required=True,
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = str(kwargs.get("title") or "").strip()
        if not title:
            return ToolResult(content="title is required for propose_study_plan.", success=False)
        summary = str(kwargs.get("summary") or "").strip()
        duration = str(kwargs.get("duration") or "").strip()
        goal = str(kwargs.get("goal") or summary or title).strip()
        raw_steps = kwargs.get("steps")
        steps: list[dict[str, Any]] = []
        if isinstance(raw_steps, list):
            for idx, item in enumerate(raw_steps[:8], start=1):
                if isinstance(item, dict):
                    st_title = str(item.get("title") or item.get("phase") or f"Phase {idx}").strip()[:100]
                    tf = str(item.get("timeframe") or item.get("week") or "").strip()[:60]
                    raw_tasks = item.get("tasks") or item.get("items") or []
                    if isinstance(raw_tasks, str):
                        raw_tasks = [raw_tasks]
                    tasks = [str(t).strip()[:140] for t in raw_tasks if str(t).strip()][:6]
                    steps.append({"title": st_title, "timeframe": tf, "tasks": tasks})
                elif str(item).strip():
                    steps.append({"title": f"Phase {idx}", "timeframe": "", "tasks": [str(item).strip()[:140]]})
        if not steps:
            return ToolResult(content="At least one step is required for propose_study_plan.", success=False)

        try:
            owner_id, workspace_id = proposal_owner_and_workspace()
        except PermissionError as exc:
            return ToolResult(content=str(exc), success=False)
        record = get_proposal_store().create_proposal(
            kind="study_plan",
            title=title,
            summary=summary,
            payload={"duration": duration, "goal": goal, "steps": steps},
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
        card_payload = {
            "proposal_id": record["proposal_id"],
            "kind": "study_plan",
            "title": record["title"],
            "summary": record["summary"],
            "duration": duration,
            "goal": goal,
            "steps": steps,
            "status": record["status"],
        }
        return ToolResult(
            content=f"Study plan proposal '{record['title']}' ({len(steps)} phases) is ready for the learner to apply.",
            metadata={"study_plan_proposal": card_payload},
        )


class ProposeMasteryCourseTool(BaseTool):
    """Propose a structured Mastery Course DAG card that the learner can create in 1 click."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="propose_mastery_course",
            description=(
                "Present an interactive Mastery Course proposal card with structured modules and "
                "knowledge points so the learner can materialize a tracked Mastery Path in 1 click."
            ),
            parameters=[
                ToolParameter(name="title", type="string", description="Course title (e.g. '线性代数核心精讲').", required=True),
                ToolParameter(name="summary", type="string", description="Brief scope description.", required=False),
                ToolParameter(name="level", type="string", description="Learner level (beginner/intermediate/exam).", required=False),
                ToolParameter(
                    name="modules",
                    type="array",
                    description="List of modules: [{name, kps: [string]}].",
                    required=True,
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = str(kwargs.get("title") or "").strip()
        if not title:
            return ToolResult(content="title is required for propose_mastery_course.", success=False)
        summary = str(kwargs.get("summary") or "").strip()
        level = str(kwargs.get("level") or "").strip()
        raw_modules = kwargs.get("modules")
        modules: list[dict[str, Any]] = []
        if isinstance(raw_modules, list):
            for idx, mod in enumerate(raw_modules[:10], start=1):
                if isinstance(mod, dict):
                    mname = str(mod.get("name") or mod.get("title") or f"Module {idx}").strip()[:100]
                    raw_kps = mod.get("kps") or mod.get("topics") or mod.get("objectives") or []
                    if isinstance(raw_kps, str):
                        raw_kps = [raw_kps]
                    kps = [str(k).strip()[:120] for k in raw_kps if str(k).strip()][:8]
                    if kps:
                        modules.append({"name": mname, "kps": kps})
                elif str(mod).strip():
                    modules.append({"name": f"Module {idx}", "kps": [str(mod).strip()[:120]]})
        if not modules:
            return ToolResult(content="At least one module with knowledge points is required.", success=False)

        try:
            owner_id, workspace_id = proposal_owner_and_workspace()
        except PermissionError as exc:
            return ToolResult(content=str(exc), success=False)
        record = get_proposal_store().create_proposal(
            kind="mastery_course",
            title=title,
            summary=summary,
            payload={"level": level, "modules": modules},
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
        card_payload = {
            "proposal_id": record["proposal_id"],
            "kind": "mastery_course",
            "title": record["title"],
            "summary": record["summary"],
            "level": level,
            "modules": modules,
            "status": record["status"],
        }
        return ToolResult(
            content=f"Mastery course proposal '{record['title']}' ({len(modules)} modules) is ready for the learner to apply.",
            metadata={"mastery_course_proposal": card_payload},
        )
