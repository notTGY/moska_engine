import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mcp import Client as MCPClient
from mcp.types import CallToolResult, TextContent
from openai import AsyncOpenAI

from moska.engine import BaseSession, BaseWorker
from moska.presets.session_with_mcp import ClientParameters, SessionWithMCP
from moska.presets.worker_with_conc import WorkerWithConc

from .prompts import NEW_TOOL_DESCRIPTION, SEND_TOOL_DESCRIPTION, SYSTEM_PROMPT

logger = logging.getLogger(__name__)


@dataclass
class Agent:
    worker: BaseWorker
    id: str
    description: str


class DecomposerSession(SessionWithMCP):
    def __init__(
        self,
        client: AsyncOpenAI,
        agents: list[Agent],
        new: Callable[[dict], dict],
        send: Callable[[dict], dict],
        mcpClient: MCPClient | None = None,
        client_parameters: ClientParameters | None = None,
        run_budget_s: float | None = None,
    ):
        super().__init__(
            client=client,
            mcpClient=mcpClient,
            client_parameters=client_parameters,
        )
        self.agents = agents
        self.new = new
        self.send = send
        self.subsessions = {}
        self.active_subsessions = set()
        self.end_event = asyncio.Event()
        self.run_budget_s = run_budget_s
        self._deadline_task = None

        self.history = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.format(
                    available_agent_types=[
                        f"| {agent.id} | {agent.description} |" for agent in agents
                    ]
                ),
            }
        ]

        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": "new",
                    "description": NEW_TOOL_DESCRIPTION,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "agent_type_id": {"type": "string"},
                        },
                        "required": ["agent_type_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "send",
                    "description": SEND_TOOL_DESCRIPTION,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "session_id": {"type": "string"},
                            "prompt": {"type": "string"},
                        },
                        "required": ["session_id", "prompt"],
                    },
                },
            },
        ]

    def close(self):
        self._cancel_deadline()
        super().close()
        for session in self.subsessions.values():
            session.close()
        self.end_event.set()

    async def execute(self, tool_calls: list[dict]):
        results = []
        for tool_call in tool_calls:
            result_content = None
            try:
                tool_name = tool_call.function.name
                tool_input = json.loads(tool_call.function.arguments)
                if tool_name == "new":
                    result = await self.new(self, tool_input)
                elif tool_name == "send":
                    result = await self.send(self, tool_input)
                elif self.mcpClient is not None:
                    result = await self.mcpClient.call_tool(tool_name, tool_input)
                else:
                    raise ValueError(f"Unknown tool name: {tool_name}")
                result_content = result.content[0].text
            except ValueError as e:
                result_content = str(e)
            except Exception as e:
                logger.exception("Error executing tool call", exc_info=e)
                result_content = str(e)
            finally:
                results.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result_content,
                    }
                )

        return results

    def _on_ready(self):
        super()._on_ready()

        if len(self.active_subsessions) == 0:
            self.end_event.set()
            self._cancel_deadline()

    def prompt(self, prompt: Any):
        if self._deadline_task is None and self.run_budget_s is not None:
            self._deadline_task = asyncio.create_task(self._watch_deadline())
        self.end_event.clear()
        super().prompt(prompt)

    async def _watch_deadline(self):
        assert self.run_budget_s is not None, (
            "Run budget is not set, but deadline scheduled"
        )
        await asyncio.sleep(self.run_budget_s)
        self._deadline_task = None
        self.close()

    def _cancel_deadline(self):
        if self._deadline_task is not None:
            self._deadline_task.cancel()
            self._deadline_task = None


class DecomposerWorker(WorkerWithConc):
    def __init__(
        self,
        client: AsyncOpenAI,
        agents: list[Agent],
        conc: int | None = None,
        client_parameters: ClientParameters | None = None,
        run_budget_s: float | None = None,
    ):
        super().__init__(conc=conc)
        self.client = client
        self.agents = agents
        self.client_parameters = client_parameters
        self.run_budget_s = run_budget_s
        self.subsessions = {}
        self.__delivery_tasks = {}

    async def initialize(self, cb: Callable[[dict], None]):
        res = await super().initialize(cb)
        for agent in self.agents:
            await agent.worker.initialize(lambda x: None)
        return res

    async def new(self, _session: DecomposerSession, tool_input: dict):
        agent_type_id = tool_input["agent_type_id"]
        try:
            agent = next(agent for agent in self.agents if agent.id == agent_type_id)
        except StopIteration:
            raise ValueError(f"Unknown agent type id: {agent_type_id}")
        session = await agent.worker.new_session()
        _session.subsessions[session.session_id] = session
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=json.dumps({"session_id": session.session_id})
                )
            ],
        )

    async def __deliver_result(self, _session: DecomposerSession, session: BaseSession):
        await session.ready.wait()
        if _session.end_event.is_set():
            self.__delivery_tasks.pop(session.session_id, None)
            return
        session.ready.clear()
        result = session.history[-1]["content"]
        content = f"From session {session.session_id}: {result}"
        _session.prompt({"role": "user", "content": content})
        _session.active_subsessions.remove(session.session_id)
        self.__delivery_tasks.pop(session.session_id)

    async def send(self, _session: DecomposerSession, tool_input: dict):
        session_id = tool_input["session_id"]
        prompt = tool_input["prompt"]
        if session_id not in _session.subsessions:
            raise ValueError(f"Unknown session id: {session_id}")
        session = _session.subsessions[session_id]
        session.prompt({"role": "user", "content": prompt})
        _session.active_subsessions.add(session_id)
        if not (session.session_id in self.__delivery_tasks):
            delivery_task = asyncio.create_task(
                self.__deliver_result(_session, session)
            )
            self.__delivery_tasks[session.session_id] = delivery_task
        result = "Message sent to session"
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps({"result": result}))],
        )

    def create_session(self) -> BaseSession:
        return DecomposerSession(
            self.client,
            new=self.new,
            send=self.send,
            agents=self.agents,
            client_parameters=self.client_parameters,
            run_budget_s=self.run_budget_s,
        )

    async def _watch_session(self, session: BaseSession):
        await session.end_event.wait()
        session.end_event.clear()
        session.end_event.set()
        self._watch_tasks.pop(session.session_id)
        self._semaphore.release()

    def close(self):
        super().close()
        for agent in self.agents:
            agent.worker.close()
        for delivery_task in self.__delivery_tasks.values():
            delivery_task.cancel()
        self.__delivery_tasks.clear()


__all__ = ["Agent", "DecomposerSession", "DecomposerWorker"]
