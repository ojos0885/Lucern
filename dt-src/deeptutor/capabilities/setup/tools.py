"""Read the configuration visible to this account."""

from __future__ import annotations

import json
from typing import Any

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult

SETUP_TOOL_NAMES = ("inspect_setup",)


def _ok(payload: Any, **metadata: Any) -> ToolResult:
    return ToolResult(
        content=json.dumps(payload, ensure_ascii=False),
        success=True,
        metadata=dict(metadata),
    )


class InspectSetupTool(BaseTool):
    """Report what the install is configured to do, and what it cannot."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="inspect_setup",
            description="Inspect current settings, available choices and setup gaps for this account.",
            parameters=[
                ToolParameter(
                    name="area",
                    type="string",
                    description=(
                        "Optional filter: 'interface' (language, theme), "
                        "'models' (chat / embedding / search), 'parsing' "
                        "(document engine). Omit for everything."
                    ),
                    required=False,
                    enum=["interface", "models", "parsing"],
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.capabilities.setup.access import can_inspect
        from deeptutor.capabilities.setup.binding import setup_gaps
        from deeptutor.services.config.settings_spec import specs_for_area

        area = str(kwargs.get("area") or "").strip().lower()
        rows: list[dict[str, Any]] = []
        for spec in specs_for_area(area):
            if not can_inspect(spec.scope):
                continue
            try:
                current = spec.read()
                choices = spec.choices()
            except Exception as exc:  # noqa: BLE001 - one bad row must not hide the rest
                rows.append({"key": spec.key, "label": spec.label, "error": str(exc)[:200]})
                continue
            rows.append(
                {
                    "key": spec.key,
                    "label": spec.label,
                    "area": spec.area,
                    "summary": spec.summary,
                    "scope": spec.scope,
                    "effect": spec.effect,
                    "effect_detail": spec.effect_detail,
                    "current": current,
                    "current_label": next(
                        (c.label for c in choices if c.value == current),
                        "" if current else "not set",
                    ),
                    "options": [
                        {
                            "value": c.value,
                            "label": c.label,
                            "description": c.description,
                            "available": c.available,
                        }
                        for c in choices
                    ],
                }
            )

        payload = {
            "settings": rows,
            "gaps": [gap.to_dict() for gap in setup_gaps()],
        }
        return _ok(payload, setup_inspect=payload)


SETUP_TOOL_TYPES: tuple[type[BaseTool], ...] = (
    InspectSetupTool,
)

__all__ = ["SETUP_TOOL_NAMES", "SETUP_TOOL_TYPES"]
