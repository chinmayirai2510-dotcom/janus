"""Owner preferences & scheduling rules tools (owner-only)."""

from __future__ import annotations

from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_preference_tools(ctx: ToolContext) -> list[ToolSpec]:
    def set_owner_preference(key: str, value: str) -> dict[str, Any]:
        saved = ctx.db.set_owner_setting(key=key, value=value)
        return {"ok": True, "status": "saved", "preference": saved}

    def get_owner_preferences() -> dict[str, Any]:
        return {"ok": True, "preferences": ctx.db.list_owner_settings()}

    return [
        ToolSpec(
            name="set_owner_preference",
            description="Save an owner scheduling rule or preference (e.g. 'no_meetings_before': '11:00', 'protect_fridays': 'true').",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "value": {"type": "string"},
                },
                "required": ["key", "value"],
            },
            handler=set_owner_preference,
        ),
        ToolSpec(
            name="get_owner_preferences",
            description="List all saved owner scheduling rules and preferences.",
            parameters={"type": "object", "properties": {}},
            handler=get_owner_preferences,
        ),
    ]
