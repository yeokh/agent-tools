"""A2A AgentExecutor that fronts ACP stdio backends."""

from __future__ import annotations

import uuid

from a2a.helpers import (
    get_message_text,
    new_task_from_user_message,
    new_text_message,
    new_text_part,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import TaskState

from a2a_proxy.session_manager import SessionManager


class ProxyAgentExecutor(AgentExecutor):
    def __init__(self, sessions: SessionManager) -> None:
        self.sessions = sessions

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        if context.current_task:
            task = context.current_task
        else:
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)

        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=task.id,
            context_id=task.context_id,
        )
        await updater.start_work(message=new_text_message("Contacting local agent…"))

        query = get_message_text(context.message).strip()
        if not query:
            await updater.failed(message=new_text_message("No text input provided."))
            return

        context_id = task.context_id
        try:
            backend = await self.sessions.get_or_create(context_id)
        except Exception as exc:  # noqa: BLE001
            await updater.failed(message=new_text_message(f"Failed to start backend: {exc}"))
            return

        artifact_id = str(uuid.uuid4())
        first = True
        produced = False
        try:
            async for event in backend.prompt(query):
                if event.kind == "text" and event.text:
                    produced = True
                    await updater.add_artifact(
                        parts=[new_text_part(text=event.text, media_type="text/plain")],
                        artifact_id=artifact_id,
                        name="reply",
                        append=not first,
                        last_chunk=False,
                    )
                    first = False
                elif event.kind == "tool":
                    await updater.update_status(
                        state=TaskState.TASK_STATE_WORKING,
                        message=new_text_message(f"[tool] {event.title or event.text}"),
                    )
                elif event.kind == "error":
                    await updater.failed(message=new_text_message(event.text or "backend error"))
                    return
                elif event.kind == "done":
                    break

            if produced:
                await updater.add_artifact(
                    parts=[new_text_part(text="", media_type="text/plain")],
                    artifact_id=artifact_id,
                    name="reply",
                    append=True,
                    last_chunk=True,
                )
            else:
                await updater.add_artifact(
                    parts=[new_text_part(text="(no agent text output)", media_type="text/plain")],
                    artifact_id=artifact_id,
                    name="reply",
                    last_chunk=True,
                )
            await updater.complete(message=new_text_message("Done."))
        except Exception as exc:  # noqa: BLE001
            await updater.failed(message=new_text_message(f"Proxy error: {exc}"))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        context_id = context.context_id
        if context_id:
            await self.sessions.cancel(context_id)
        if context.current_task:
            updater = TaskUpdater(
                event_queue=event_queue,
                task_id=context.current_task.id,
                context_id=context.current_task.context_id,
            )
            await updater.cancel(message=new_text_message("Canceled."))
