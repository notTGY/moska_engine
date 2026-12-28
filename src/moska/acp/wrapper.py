import asyncio
import os
from typing import Any

from acp import PROTOCOL_VERSION, InitializeResponse, NewSessionResponse, PromptResponse
from acp.schema import AgentMessageChunk, TextContentBlock

from moska.engine import BaseWorker


class ACPWrapper:
    def __init__(self, worker: BaseWorker):
        self.worker = worker
        self._conn = None
        self._initialized = False
        self._streamed: set[str] = set()
        self._tasks: set[asyncio.Task] = set()

    def on_connect(self, conn: Any) -> None:
        self._conn = conn

    async def initialize(
        self, protocol_version: int, **kwargs: Any
    ) -> InitializeResponse:
        if not self._initialized:
            await self.worker.initialize(self._dispatch)
            self._initialized = True
        return InitializeResponse(protocol_version=PROTOCOL_VERSION)

    async def new_session(self, cwd: str, **kwargs: Any) -> NewSessionResponse:
        self._apply_cwd(os.path.abspath(cwd or "."))
        session = await self.worker.new_session()
        session_id = session.session_id

        def cb(event: dict[str, Any]) -> None:
            payload = (
                event
                if event.get("session_id")
                else {**event, "session_id": session_id}
            )
            self._dispatch(payload)

        session.cb = cb
        return NewSessionResponse(session_id=session_id)

    async def prompt(
        self, session_id: str, prompt: list[Any], **kwargs: Any
    ) -> PromptResponse:
        session = self.worker.sessions[session_id]
        self._streamed.discard(session_id)
        text = "".join(
            (
                block.get("text")
                if isinstance(block, dict)
                else getattr(block, "text", None)
            )
            or ""
            for block in prompt
        )
        await self.worker.prompt(
            session_id=session_id,
            prompt={"role": "user", "content": text},
        )
        done = getattr(session, "end_event", None) or session.ready
        await done.wait()
        done.clear()
        pending = list(self._tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        return PromptResponse(stop_reason="end_turn")

    def close(self) -> None:
        self.worker.close()
        self._initialized = False
        self._conn = None

    def _apply_cwd(self, cwd: str) -> None:
        if hasattr(self.worker, "cwd"):
            self.worker.cwd = cwd
        for agent in getattr(self.worker, "agents", None) or []:
            worker = getattr(agent, "worker", None)
            if worker is not None and hasattr(worker, "cwd"):
                worker.cwd = cwd

    def _dispatch(self, event: dict[str, Any]) -> None:
        task = asyncio.get_running_loop().create_task(self._forward(event))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _forward(self, event: dict[str, Any]) -> None:
        if self._conn is None:
            return
        update = event.get("update", event)
        if update.get("session_update") != "agent_message_chunk":
            return
        session_id = event.get("session_id")
        text = self._assistant_text(session_id, update.get("content"))
        if text:
            await self._conn.session_update(
                session_id=session_id,
                update=AgentMessageChunk(content=TextContentBlock(text=text)),
            )

    def _assistant_text(self, session_id: str, content: Any) -> str | None:
        if getattr(content, "type", None) == "content.delta":
            delta = getattr(content, "delta", None)
            if delta:
                self._streamed.add(session_id)
                return str(delta)
            return None
        if getattr(content, "session_update", None) == "agent_message_chunk":
            return getattr(getattr(content, "content", None), "text", None)
        if session_id in self._streamed:
            return None
        choices = getattr(content, "choices", None) or []
        if not choices:
            return None
        return getattr(choices[0].message, "content", None)
