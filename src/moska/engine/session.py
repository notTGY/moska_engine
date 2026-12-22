import asyncio
import inspect
import logging
import uuid
from copy import deepcopy
from typing import Any

logger = logging.getLogger(__name__)

initial_history = [{"role": "system", "content": "You are a helpful assistant."}]
initial_tools = []


class BaseSession:
    def __init__(self, max_turns: int | None = None):
        session_id = str(uuid.uuid4())
        self.session_id = session_id
        self.max_turns = max_turns
        self.tools = deepcopy(initial_tools)
        self.history = deepcopy(initial_history)
        self._messages = []
        self._inbox: asyncio.Queue = asyncio.Queue()
        self.ready = asyncio.Event()

        def default_callback(*values: Any, **kwargs: Any) -> None:
            raise NotImplementedError("callback must be set")

        self.cb = default_callback
        self.__task = None
        self.__turn_count = 0

    def __str__(self):
        return (
            f"Session(\n"
            f"  history={self.history}\n"
            f"  pending={self._inbox.qsize()}, messages={self._messages}\n"
            f")"
        )

    def prompt(self, prompt: Any):
        self.ready.clear()
        self._inbox.put_nowait(prompt)
        if self.__task is None:
            self.__task = asyncio.create_task(self._agent_loop())

    def close(self):
        if self.__task:
            self.__task.cancel()
        self.__task = None

    async def invoke(self, messages: list[dict]):
        raise NotImplementedError("invoke must be set")

    async def execute(self, tool_calls: list[dict]):
        raise NotImplementedError("execute must be set")

    async def _emit(self, update: dict):
        try:
            result = self.cb({"session_id": self.session_id, "update": update})
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception("Error in callback for session %s", self.session_id)

    def _on_ready(self):
        self.ready.set()

    async def _agent_loop(self):
        self._messages = self.history.copy()
        __has_tool_results = False
        while True:
            if self._inbox.empty() and not __has_tool_results:
                self._on_ready()
                self.history = self._messages
                self._messages = []

                incoming = await self._inbox.get()
                self._messages = self.history.copy()
                self._messages.append(incoming)

            while not self._inbox.empty():
                incoming = self._inbox.get_nowait()
                self._messages.append(incoming)

            try:
                result = await self.invoke(self._messages)
                self._messages.append(
                    {
                        "role": "assistant",
                        "content": result.choices[0].message.content,
                        "tool_calls": result.choices[0].message.tool_calls,
                    }
                )
                await self._emit(
                    {
                        "session_update": "agent_message_chunk",
                        "content": result,
                    }
                )
                tool_calls = result.choices[0].message.tool_calls or []
                tool_results = []
                if len(tool_calls) > 0:
                    tool_results = await self.execute(tool_calls)
                __has_tool_results = len(tool_results) > 0
                if __has_tool_results:
                    self._messages.extend(tool_results)
                    await self._emit(
                        {
                            "session_update": "tool_results",
                            "content": tool_results,
                        }
                    )
                self.__turn_count += 1
                if self.max_turns is not None and self.__turn_count >= self.max_turns:
                    self.history = self._messages
                    self._messages = []
                    self._on_ready()
                    await self._emit(
                        {
                            "session_update": "error",
                            "content": {"type": "Turn budget exhausted"},
                        }
                    )
                    self.close()
                    return
            except Exception as e:
                await self._emit(
                    {
                        "session_update": "error",
                        "content": {"type": type(e).__name__, "message": str(e)},
                    }
                )
                logger.exception("Error in agent loop for session %s", self.session_id)
