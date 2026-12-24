import asyncio
import logging
import os
from typing import Any

from acp import PROTOCOL_VERSION, InitializeResponse, NewSessionResponse, PromptResponse
from acp.exceptions import RequestError
from acp.interfaces import Client
from acp.schema import (
    AgentMessageChunk,
    CloseSessionResponse,
    ContentToolCallContent,
    ListSessionsResponse,
    SessionInfo,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
)

from moska.engine import BaseWorker

logger = logging.getLogger(__name__)


def _prompt_text(prompt: list[Any]) -> str:
    parts: list[str] = []
    for block in prompt:
        text = block.get("text") if isinstance(block, dict) else getattr(block, "text", None)
        if text:
            parts.append(text)
    return "".join(parts)


def _normalize_event(event: dict[str, Any]) -> tuple[str | None, str | None, Any]:
    if "update" in event:
        update = event["update"] or {}
        return event.get("session_id"), update.get("session_update"), update.get("content")
    return event.get("session_id"), event.get("session_update"), event.get("content")


def _tool_call_fields(tool_call: Any) -> tuple[str, str, Any]:
    if isinstance(tool_call, dict):
        function = tool_call.get("function") or {}
        return (
            tool_call.get("id") or "",
            function.get("name") or "tool",
            function.get("arguments"),
        )
    function = getattr(tool_call, "function", None)
    return (
        getattr(tool_call, "id", "") or "",
        getattr(function, "name", None) or "tool",
        getattr(function, "arguments", None),
    )


def _completion_message(content: Any) -> Any | None:
    choices = getattr(content, "choices", None)
    if not choices:
        return None
    return getattr(choices[0], "message", None)


def _text_content(text: str) -> TextContentBlock:
    return TextContentBlock(text=text)


class ACPWrapper:
    def __init__(self, worker: BaseWorker):
        self.worker = worker
        self._conn: Client | None = None
        self._initialized = False
        self._default_cwd = os.path.abspath(".")
        self._session_cwd: dict[str, str] = {}
        self._streamed: dict[str, bool] = {}
        self._cancelled: dict[str, asyncio.Event] = {}
        self._update_tasks: set[asyncio.Task[None]] = set()

    def on_connect(self, conn: Client) -> None:
        self._conn = conn

    async def initialize(self, protocol_version: int, **kwargs: Any) -> InitializeResponse:
        if not self._initialized:
            await self.worker.initialize(self._dispatch_update)
            self._initialized = True
        return InitializeResponse(protocol_version=PROTOCOL_VERSION)

    async def new_session(self, cwd: str, **kwargs: Any) -> NewSessionResponse:
        session_cwd = os.path.abspath(cwd or self._default_cwd)
        self._apply_cwd(session_cwd)
        session = await self.worker.new_session()
        self._bind_session(session)
        self._session_cwd[session.session_id] = session_cwd
        self._cancelled[session.session_id] = asyncio.Event()
        return NewSessionResponse(session_id=session.session_id)

    async def prompt(
        self, session_id: str, prompt: list[Any], **kwargs: Any
    ) -> PromptResponse:
        session = self._get_session(session_id)
        cancelled = self._cancelled.setdefault(session_id, asyncio.Event())
        cancelled.clear()
        self._streamed[session_id] = False
        await self.worker.prompt(
            session_id=session_id,
            prompt={"role": "user", "content": _prompt_text(prompt)},
        )
        stop_reason = await self._wait_for_turn(session, cancelled)
        await self._flush_updates()
        return PromptResponse(stop_reason=stop_reason)

    async def list_sessions(
        self, cwd: str | None = None, cursor: str | None = None, **kwargs: Any
    ) -> ListSessionsResponse:
        sessions = []
        for session_id in self.worker.sessions:
            session_cwd = self._session_cwd.get(session_id, self._default_cwd)
            if cwd is not None and os.path.abspath(cwd) != session_cwd:
                continue
            sessions.append(SessionInfo(session_id=session_id, cwd=session_cwd))
        return ListSessionsResponse(sessions=sessions)

    async def close_session(
        self, session_id: str, **kwargs: Any
    ) -> CloseSessionResponse:
        session = self.worker.sessions.pop(session_id, None)
        if session is not None:
            session.close()
        self._session_cwd.pop(session_id, None)
        self._streamed.pop(session_id, None)
        cancelled = self._cancelled.pop(session_id, None)
        if cancelled is not None:
            cancelled.set()
        return CloseSessionResponse()

    async def cancel(self, session_id: str, **kwargs: Any) -> None:
        session = self.worker.sessions.get(session_id)
        if session is None:
            return
        session.close()
        session.ready.set()
        end_event = getattr(session, "end_event", None)
        if end_event is not None:
            end_event.set()
        cancelled = self._cancelled.setdefault(session_id, asyncio.Event())
        cancelled.set()

    def close(self) -> None:
        self.worker.close()
        self._initialized = False
        self._session_cwd.clear()
        self._streamed.clear()
        self._cancelled.clear()
        self._update_tasks.clear()
        self._conn = None

    def _bind_session(self, session: Any) -> None:
        session_id = session.session_id

        def session_cb(event: dict[str, Any]) -> None:
            payload = event if event.get("session_id") else {**event, "session_id": session_id}
            self._dispatch_update(payload)

        session.cb = session_cb

    def _dispatch_update(self, event: dict[str, Any]) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.exception("Worker update received outside a running event loop")
            return
        task = loop.create_task(self._on_worker_update(event))
        self._update_tasks.add(task)
        task.add_done_callback(self._update_tasks.discard)

    async def _flush_updates(self) -> None:
        while self._update_tasks:
            await asyncio.gather(*list(self._update_tasks), return_exceptions=True)

    def _apply_cwd(self, cwd: str) -> None:
        if hasattr(self.worker, "cwd"):
            self.worker.cwd = cwd
        for agent in getattr(self.worker, "agents", None) or []:
            worker = getattr(agent, "worker", None)
            if worker is not None and hasattr(worker, "cwd"):
                worker.cwd = cwd

    def _get_session(self, session_id: str) -> Any:
        try:
            return self.worker.sessions[session_id]
        except KeyError as exc:
            raise RequestError.invalid_params({"session_id": session_id}) from exc

    async def _wait_for_turn(self, session: Any, cancelled: asyncio.Event) -> str:
        end_event = getattr(session, "end_event", None)
        done = end_event if end_event is not None else session.ready
        wait_done = asyncio.create_task(done.wait())
        wait_cancel = asyncio.create_task(cancelled.wait())
        _, pending = await asyncio.wait(
            {wait_done, wait_cancel},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if cancelled.is_set():
            return "cancelled"
        done.clear()
        return "end_turn"

    async def _on_worker_update(self, event: dict[str, Any]) -> None:
        if self._conn is None:
            return
        session_id, update_type, content = _normalize_event(event)
        if not session_id or not update_type:
            return
        try:
            await self._forward_update(session_id, update_type, content)
        except Exception:
            logger.exception("Error forwarding worker update for session %s", session_id)

    async def _forward_update(
        self, session_id: str, update_type: str, content: Any
    ) -> None:
        if getattr(content, "session_update", None):
            await self._conn.session_update(session_id=session_id, update=content)
            if update_type == "agent_message_chunk":
                text = getattr(getattr(content, "content", None), "text", None)
                if text:
                    self._streamed[session_id] = True
            return

        if update_type == "agent_message_chunk":
            await self._forward_message_chunk(session_id, content)
            return
        if update_type == "tool_results":
            await self._forward_tool_results(session_id, content)
            return
        if update_type == "error":
            await self._forward_error(session_id, content)

    async def _forward_message_chunk(self, session_id: str, content: Any) -> None:
        event_type = getattr(content, "type", None)
        if event_type == "content.delta":
            delta = getattr(content, "delta", None)
            if delta:
                self._streamed[session_id] = True
                await self._send_text(session_id, str(delta))
            return

        message = _completion_message(content)
        if message is None:
            text = getattr(getattr(content, "content", None), "text", None)
            if text:
                await self._send_text(session_id, text)
            return

        tool_calls = getattr(message, "tool_calls", None) or []
        for tool_call in tool_calls:
            tool_call_id, name, raw_input = _tool_call_fields(tool_call)
            if not tool_call_id:
                continue
            await self._conn.session_update(
                session_id=session_id,
                update=ToolCallStart(
                    tool_call_id=tool_call_id,
                    title=name,
                    name=name,
                    kind="other",
                    status="in_progress",
                    raw_input=raw_input,
                ),
            )

        text = getattr(message, "content", None)
        if text and not self._streamed.get(session_id):
            await self._send_text(session_id, text)

    async def _forward_tool_results(self, session_id: str, content: Any) -> None:
        if not isinstance(content, list):
            return
        for result in content:
            if isinstance(result, dict):
                tool_call_id = result.get("tool_call_id")
                tool_content = result.get("content")
            else:
                tool_call_id = getattr(result, "tool_call_id", None)
                tool_content = getattr(result, "content", None)
            if not tool_call_id:
                continue
            text = "" if tool_content is None else str(tool_content)
            await self._conn.session_update(
                session_id=session_id,
                update=ToolCallProgress(
                    tool_call_id=tool_call_id,
                    status="completed",
                    content=[
                        ContentToolCallContent(content=_text_content(text)),
                    ],
                    raw_output=tool_content,
                ),
            )

    async def _forward_error(self, session_id: str, content: Any) -> None:
        if isinstance(content, dict):
            message = content.get("message") or content.get("type") or str(content)
        else:
            message = str(content)
        await self._send_text(session_id, f"Error: {message}")

    async def _send_text(self, session_id: str, text: str) -> None:
        await self._conn.session_update(
            session_id=session_id,
            update=AgentMessageChunk(content=_text_content(text)),
        )
