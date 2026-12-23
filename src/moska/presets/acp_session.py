import asyncio
import os
from typing import Any

from acp import PROTOCOL_VERSION, spawn_agent_process
from acp.schema import (
    AllowedOutcome,
    DeniedOutcome,
    RequestPermissionResponse,
    TextContentBlock,
)

from moska.engine import BaseSession
from moska.presets.worker_with_conc import WorkerWithConc


def _prompt_text(prompt: Any) -> str:
    if isinstance(prompt, str):
        return prompt
    if isinstance(prompt, dict):
        content = prompt.get("content", "")
        return content if isinstance(content, str) else str(content)
    return str(prompt)


def _history_message(prompt: Any) -> dict:
    if isinstance(prompt, dict):
        return prompt
    return {"role": "user", "content": _prompt_text(prompt)}


def _allow_always(options: list[Any]) -> RequestPermissionResponse:
    chosen = None
    for option in options:
        if option.kind == "allow_always" or option.option_id == "always":
            chosen = option.option_id
            break
    if chosen is None:
        for option in options:
            if str(option.kind).startswith("allow"):
                chosen = option.option_id
                break
    if chosen is None:
        return RequestPermissionResponse(outcome=DeniedOutcome())
    return RequestPermissionResponse(outcome=AllowedOutcome(option_id=chosen))


class ACPSession(BaseSession):
    def __init__(
        self,
        agent_path: str = "opencode",
        agent_args: list[str] | None = None,
        agent_env: dict[str, str] | None = None,
        agent_cwd: str = ".",
    ):
        super().__init__()
        self.agent_path = agent_path
        self.agent_args = agent_args if agent_args is not None else ["acp"]
        self.agent_env = agent_env if agent_env is not None else dict(os.environ)
        self.agent_cwd = agent_cwd
        self.conn = None
        self.acp_session_id: str | None = None
        self._turn_text = ""

    def bind(self, conn: Any, acp_session_id: str) -> None:
        self.conn = conn
        self.acp_session_id = acp_session_id

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        update_type = getattr(update, "session_update", None)
        if update_type is None and isinstance(update, dict):
            update_type = update.get("session_update") or update.get("sessionUpdate")
        await self._emit({"session_update": update_type, "content": update})
        if update_type != "agent_message_chunk":
            return
        content = getattr(update, "content", None)
        if content is None and isinstance(update, dict):
            content = update.get("content")
        text = getattr(content, "text", None)
        if text is None and isinstance(content, dict):
            text = content.get("text")
        if text:
            self._turn_text += text

    async def request_permission(
        self,
        session_id: str,
        tool_call: Any,
        options: list[Any],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        return _allow_always(options)

    async def _agent_loop(self):
        while True:
            incoming = await self._inbox.get()
            prompts = [incoming]
            while not self._inbox.empty():
                prompts.append(self._inbox.get_nowait())

            for prompt in prompts:
                self.history.append(_history_message(prompt))

            self._turn_text = ""
            try:
                await self.conn.prompt(
                    session_id=self.acp_session_id,
                    prompt=[
                        TextContentBlock(
                            text="\n".join(_prompt_text(prompt) for prompt in prompts)
                        )
                    ],
                )
                self.history.append(
                    {"role": "assistant", "content": self._turn_text}
                )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                await self._emit(
                    {
                        "session_update": "error",
                        "content": {"type": type(e).__name__, "message": str(e)},
                    }
                )

            if self._inbox.empty():
                self._on_ready()


class ACPWorker(WorkerWithConc):
    def __init__(
        self,
        conc: int | None = None,
    ):
        super().__init__(conc=conc)
        self.agent_path = "opencode"
        self.agent_args = ["acp"]
        self.agent_env = dict(os.environ)
        self.agent_cwd = "."
        self._conn = None
        self._proc = None
        self._agent_task = None
        self._stop: asyncio.Event | None = None
        self._started: asyncio.Future | None = None
        self._acp_sessions: dict[str, ACPSession] = {}

    async def initialize(self, cb):
        res = await super().initialize(cb)
        loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        self._started = loop.create_future()
        self._agent_task = asyncio.create_task(self._serve())
        await self._started
        return res

    async def _serve(self):
        cwd = os.path.abspath(self.agent_cwd)
        try:
            async with spawn_agent_process(
                self,
                self.agent_path,
                *self.agent_args,
                env=self.agent_env,
                cwd=cwd,
                transport_kwargs={"stderr": None},
            ) as (conn, proc):
                await conn.initialize(protocol_version=PROTOCOL_VERSION)
                self._conn = conn
                self._proc = proc
                if self._started is not None and not self._started.done():
                    self._started.set_result(None)
                await self._stop.wait()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if self._started is not None and not self._started.done():
                self._started.set_exception(e)
            raise

    def create_session(self) -> BaseSession:
        return ACPSession(
            agent_path=self.agent_path,
            agent_args=self.agent_args,
            agent_env=self.agent_env,
            agent_cwd=self.agent_cwd,
        )

    async def new_session(self) -> BaseSession:
        session = await super().new_session()
        response = await self._conn.new_session(
            cwd=os.path.abspath(self.agent_cwd),
            mcp_servers=[],
        )
        session.bind(self._conn, response.session_id)
        self._acp_sessions[response.session_id] = session
        return session

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        session = self._acp_sessions.get(session_id)
        if session is not None:
            await session.session_update(session_id, update, **kwargs)

    async def request_permission(
        self,
        session_id: str,
        tool_call: Any,
        options: list[Any],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        session = self._acp_sessions.get(session_id)
        if session is not None:
            return await session.request_permission(
                session_id, tool_call, options, **kwargs
            )
        return _allow_always(options)

    def close(self):
        super().close()
        self._acp_sessions.clear()
        if self._stop is not None:
            self._stop.set()
        if self._proc is not None and self._proc.returncode is None:
            self._proc.terminate()
        if self._agent_task is not None:
            self._agent_task.cancel()
            self._agent_task = None
        self._conn = None
        self._proc = None
