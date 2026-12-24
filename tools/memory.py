"""Long-term memory tools powered by SQLite FTS5 (owner-only, zero paid embeddings)."""

from __future__ import annotations

from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_memory_tools(ctx: ToolContext) -> list[ToolSpec]:
    def search_memory(query: str, limit: int = 5) -> dict[str, Any]:
        hits = ctx.db.search_memories(query=query, limit=max(1, min(int(limit), 10)))
        return {"ok": True, "memories": hits}

    def save_memory(subject: str, content: str, tags: str = "") -> dict[str, Any]:
        mem_id = ctx.db.add_memory(subject=subject.strip(), content=content.strip(), tags=tags.strip())
        return {"ok": True, "status": "saved", "id": mem_id}

    def list_memories(limit: int = 10) -> dict[str, Any]:
        return {"ok": True, "memories": ctx.db.list_memories(limit=max(1, min(int(limit), 25)))}

    def forget_memory(memory_id: int) -> dict[str, Any]:
        deleted = ctx.db.delete_memory(int(memory_id))
        return {"ok": deleted, "status": "deleted" if deleted else "not_found", "id": int(memory_id)}

    return [
        ToolSpec(
            name="search_memory",
            description="Search the owner's long-term notes and memories using full-text search.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Person, topic, or keyword to look up."},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
            handler=search_memory,
            filler_phrase="Checking your notes.",
        ),
        ToolSpec(
            name="save_memory",
            description="Save a new note or fact to the owner's long-term memory.",
            parameters={
                "type": "object",
                "properties": {
                    "subject": {"type": "string"},
                    "content": {"type": "string"},
                    "tags": {"type": "string"},
                },
                "required": ["subject", "content"],
            },
            handler=save_memory,
        ),
        ToolSpec(
            name="list_memories",
            description="List the most recent saved notes and memories.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
            handler=list_memories,
        ),
        ToolSpec(
            name="forget_memory",
            description="Delete a saved memory by its ID.",
            parameters={
                "type": "object",
                "properties": {"memory_id": {"type": "integer"}},
                "required": ["memory_id"],
            },
            handler=forget_memory,
        ),
    ]
