import json
import logging
from collections.abc import Callable
from dataclasses import dataclass

from mcp import Client as MCPClient
from mcp.types import CallToolResult, TextContent
from openai import AsyncOpenAI, ChatCompletion

from moska.engine import BaseSession, BaseWorker
from moska.presets.session_with_mcp import ClientParameters, SessionWithMCP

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
        mcpClient: MCPClient | None = None,
        client_parameters: ClientParameters | None = None,
    ):
        super().__init__(
            client=client, mcpClient=mcpClient, client_parameters=client_parameters
        )
        self.agents = agents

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

        self.subsessions = {}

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

    async def new(self, tool_input: dict):
        agent_type_id = tool_input["agent_type_id"]
        try:
            agent = next(agent for agent in self.agents if agent.id == agent_type_id)
        except StopIteration:
            raise ValueError(f"Unknown agent type id: {agent_type_id}")
        session = await agent.worker.new_session()
        self.subsessions[session.session_id] = session
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=json.dumps({"session_id": session.session_id})
                )
            ],
        )

    async def send(self, tool_input: dict):
        session_id = tool_input["session_id"]
        prompt = tool_input["prompt"]
        if session_id not in self.subsessions:
            raise ValueError(f"Unknown session id: {session_id}")
        session = self.subsessions[session_id]
        session.prompt({"role": "user", "content": prompt})
        result = "success"
        await session.end_event.wait()
        session.end_event.clear()
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps({"result": result}))],
        )

    async def execute(self, tool_calls: list[dict]):
        results = []
        for tool_call in tool_calls:
            try:
                tool_name = tool_call.function.name
                tool_input = json.loads(tool_call.function.arguments)
                if tool_name == "new":
                    result = await self.new(tool_input)
                elif tool_name == "send":
                    result = await self.send(tool_input)
                elif self.mcpClient is not None:
                    result = await self.mcpClient.call_tool(tool_name, tool_input)
                else:
                    raise ValueError(f"Unknown tool name: {tool_name}")
                results.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result.content[0].text,
                    }
                )
            except Exception as e:
                logger.exception("Error executing tool call", exc_info=e)
                results.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(e),
                    }
                )
        return results


class DecomposerWorker(BaseWorker):
    def __init__(
        self,
        client: AsyncOpenAI,
        agents: list[Agent],
        client_parameters: ClientParameters | None = None,
    ):
        super().__init__()
        self.client = client
        self.agents = agents
        self.client_parameters = client_parameters
        self.subsessions = {}

    def callback_for_agent_id(self, agent_id: str):
        def cb(x):
            if not "update" in x:
                return
            if not x["update"]["session_update"] == "agent_message_chunk":
                return
            session_id = x["session_id"]
            print(f"Callback for agent {agent_id}; session {session_id}", x)

        return cb

    async def initialize(self, cb: Callable[[dict], None]):
        res = await super().initialize(cb)
        for agent in self.agents:
            await agent.worker.initialize(self.callback_for_agent_id(agent.id))
        return res

    def create_session(self) -> BaseSession:
        return DecomposerSession(
            self.client,
            agents=self.agents,
            client_parameters=self.client_parameters,
        )


__all__ = ["Agent", "DecomposerSession", "DecomposerWorker"]
