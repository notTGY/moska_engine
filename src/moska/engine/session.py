import asyncio
import inspect
import logging
import uuid
from copy import deepcopy
from typing import Any, Callable

logger = logging.getLogger(__name__)

initial_history = [{"role": "system", "content": "You are a helpful assistant."}]
initial_tools = []


class Session:
    def __init__(self, cb: Callable):
        session_id = str(uuid.uuid4())
        self.session_id = session_id
        self.tools = deepcopy(initial_tools)
        self.history = deepcopy(initial_history)
        self.pending = []
        self.__messages = []
        self.status = "ready"
        self.pending_changed = asyncio.Event()
        self.end_event = asyncio.Event()
        self.cb = cb
        self.__task = None

    def __str__(self):
        return (
            f"Session(\n"
            f"  status={self.status}, history={self.history}\n"
            f"  pending={self.pending}, messages={self.__messages}\n"
            f")"
        )

    def prompt(self, prompt: Any):
        self.pending.append(prompt)
        self.pending_changed.set()
        if not self.__task:
            self.__task = asyncio.create_task(self.__agent_loop())

    def close(self):
        if self.__task:
            self.__task.cancel()
        self.__task = None

    async def invoke(self, messages: list[dict]):
        raise "invoke must be set"

    async def _update(self, update: dict):
        try:
            result = self.cb({"session_id": self.session_id, "update": update})
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception("Error in callback for session %s", self.session_id)

    async def __agent_loop(self):
        await self.pending_changed.wait()
        self.pending_changed.clear()
        self.status = "processing"
        self.__messages = self.history.copy()

        while True:
            if not self.pending:
                self.status = "ready"
                self.end_event.set()
                await self.pending_changed.wait()
                self.pending_changed.clear()
                self.status = "processing"
                self.__messages = self.history.copy()

            self.__messages = self.__messages + self.pending
            self.pending = []

            try:
                result = await self.invoke(self.__messages)
                self.__messages.append(result)
                await self._update(
                    {
                        "session_update": "agent_message_chunk",
                        "content": result,
                    }
                )
            except Exception as e:
                await self._update(
                    {
                        "session_update": "error",
                        "content": {"type": type(e).__name__, "message": str(e)},
                    }
                )
            finally:
                self.history = self.__messages
                self.__messages = []
