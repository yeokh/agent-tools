"""AgentExecutor for the OpenAI-compatible demo agent."""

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

from a2a_server.llm import OpenAICompatAgent


class OpenAIAgentExecutor(AgentExecutor):
    def __init__(self, agent: OpenAICompatAgent | None = None) -> None:
        self.agent = agent or OpenAICompatAgent()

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
        await updater.start_work(message=new_text_message("Calling LLM…"))

        query = get_message_text(context.message).strip()
        if not query:
            await updater.failed(message=new_text_message("No text input provided."))
            return

        artifact_id = str(uuid.uuid4())
        first = True
        produced = False
        try:
            async for text in self.agent.stream(query):
                produced = True
                await updater.add_artifact(
                    parts=[new_text_part(text=text, media_type="text/plain")],
                    artifact_id=artifact_id,
                    name="reply",
                    append=not first,
                    last_chunk=False,
                )
                first = False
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
                    parts=[new_text_part(text="(empty model response)", media_type="text/plain")],
                    artifact_id=artifact_id,
                    name="reply",
                    last_chunk=True,
                )
            await updater.complete(message=new_text_message("Done."))
        except Exception as exc:  # noqa: BLE001 - surface as task failure
            await updater.failed(message=new_text_message(f"LLM error: {exc}"))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        if not context.current_task:
            return
        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=context.current_task.id,
            context_id=context.current_task.context_id,
        )
        await updater.cancel(message=new_text_message("Canceled."))
