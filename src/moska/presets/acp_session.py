import logging
import os
from typing import Any

from acp import PROTOCOL_VERSION, spawn_agent_process
from acp.schema import AllowedOutcome, RequestPermissionResponse, TextContentBlock

from moska.engine import BaseSession
from moska.presets.worker_with_conc import WorkerWithConc

logger = logging.getLogger(__name__)


class ACPSession(BaseSession):
    def __init__(self, conn: Any, acp_session_id: str):
        super().__init__()
        self.conn = conn
        self.acp_session_id = acp_session_id
        self.text = ""

    async def _agent_loop(self):
        while True:
            prompt = await self._inbox.get()
            content = prompt["content"] if isinstance(prompt, dict) else str(prompt)
            self.history.append({"role": "user", "content": content})
            self.text = ""
            try:
                await self.conn.prompt(
                    session_id=self.acp_session_id,
                    prompt=[TextContentBlock(text=content)],
                )
                self.history.append({"role": "assistant", "content": self.text})
            except Exception as e:
                logger.exception(f"Error in agent loop session {self.acp_session_id}")
                await self._emit(
                    {
                        "session_update": "error",
                        "content": {"type": type(e).__name__, "message": str(e)},
                    }
                )
            self._on_ready()


class ACPWorker(WorkerWithConc):
    def __init__(self, conc: int | None = None):
        super().__init__(conc=conc)
        self.cwd = os.path.abspath(".")
        self._spawn = None
        self._conn = None
        self._proc = None
        self._acp_sessions: dict[str, ACPSession] = {}

    async def initialize(self, cb):
        result = await super().initialize(cb)
        self._spawn = spawn_agent_process(
            self,
            "opencode",
            "acp",
            env=dict(os.environ),
            cwd=self.cwd,
            transport_kwargs={"stderr": None},
        )
        self._conn, self._proc = await self._spawn.__aenter__()
        await self._conn.initialize(protocol_version=PROTOCOL_VERSION)
        return result

    def create_session(self) -> BaseSession:
        return ACPSession(self._conn, "")

    async def new_session(self) -> BaseSession:
        session = await super().new_session()
        response = await self._conn.new_session(cwd=self.cwd, mcp_servers=[])
        session.acp_session_id = response.session_id
        self._acp_sessions[response.session_id] = session
        return session

    async def session_update(self, session_id: str, update: Any, **kwargs: Any) -> None:
        session = self._acp_sessions.get(session_id)
        if session is None:
            return
        await session._emit(
            {"session_update": update.session_update, "content": update}
        )
        if update.session_update == "agent_message_chunk":
            text = getattr(update.content, "text", None)
            if text:
                session.text += text

    async def request_permission(
        self, session_id: str, tool_call: Any, options: list[Any], **kwargs: Any
    ) -> RequestPermissionResponse:
        option = next(item for item in options if item.kind == "allow_always")
        return RequestPermissionResponse(
            outcome=AllowedOutcome(option_id=option.option_id)
        )

    def close(self):
        super().close()
        self._acp_sessions.clear()
        if self._proc is not None and self._proc.returncode is None:
            self._proc.terminate()
        self._conn = None
        self._proc = None
        self._spawn = None
