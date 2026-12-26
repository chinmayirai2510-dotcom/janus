"""Google Tasks tools (owner-only, backed by SQLite fake adapter by default)."""

from __future__ import annotations

from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_task_tools(ctx: ToolContext) -> list[ToolSpec]:
    def list_tasks(include_completed: bool = False) -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_list_tasks

            return {"ok": True, "source": "google_tasks", "tasks": google_list_tasks(gsvcs, include_completed=bool(include_completed))}
        tasks = ctx.db.list_tasks(include_completed=bool(include_completed))
        return {"ok": True, "tasks": tasks}

    def add_task(title: str, due_iso: str = "", notes: str = "") -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_add_task

            task = google_add_task(gsvcs, title=title.strip(), due_iso=due_iso.strip(), notes=notes.strip())
            return {"ok": True, "status": "added", "source": "google_tasks", "task": task}
        task = ctx.db.add_task(title=title.strip(), due_iso=due_iso.strip(), notes=notes.strip())
        return {"ok": True, "status": "added", "task": task}

    def complete_task(task_id: str | int) -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_complete_task

            res = google_complete_task(gsvcs, task_id=str(task_id))
            return {"ok": True, "status": "completed", "source": "google_tasks", "task": res}
        done = ctx.db.complete_task(int(task_id))
        return {"ok": done, "status": "completed" if done else "not_found", "task_id": int(task_id)}

    def delete_task(task_id: int) -> dict[str, Any]:
        deleted = ctx.db.delete_task(int(task_id))
        return {"ok": deleted, "status": "deleted" if deleted else "not_found", "task_id": int(task_id)}

    return [
        ToolSpec(
            name="list_tasks",
            description="List the owner's tasks.",
            parameters={
                "type": "object",
                "properties": {"include_completed": {"type": "boolean"}},
            },
            handler=list_tasks,
            filler_phrase="Checking your tasks.",
        ),
        ToolSpec(
            name="add_task",
            description="Add a new task for the owner.",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "due_iso": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": ["title"],
            },
            handler=add_task,
        ),
        ToolSpec(
            name="complete_task",
            description="Mark a task as completed by ID.",
            parameters={
                "type": "object",
                "properties": {"task_id": {"type": "integer"}},
                "required": ["task_id"],
            },
            handler=complete_task,
        ),
        ToolSpec(
            name="delete_task",
            description="Delete a task by ID.",
            parameters={
                "type": "object",
                "properties": {"task_id": {"type": "integer"}},
                "required": ["task_id"],
            },
            handler=delete_task,
        ),
    ]
