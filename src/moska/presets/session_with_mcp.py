import json
from dataclasses import asdict, dataclass
from typing import Any

from mcp import Client as MCPClient
from openai import AsyncOpenAI

from moska.engine import BaseSession
from moska.presets.worker_with_conc import WorkerWithConc


@dataclass
class ClientParameters:
    model: str = "gpt-4o"
    temperature: float | None = None
    top_p: float | None = None
    presence_penalty: float | None = None
    extra_body: dict[str, Any] | None = None


class SessionWithMCP(BaseSession):
    def __init__(
        self,
        client: AsyncOpenAI,
        mcpClient: MCPClient | None = None,
        client_parameters: ClientParameters | None = None,
        max_turns: int | None = None,
    ):
        super().__init__(max_turns=max_turns)
        self.client = client
        self.mcpClient = mcpClient
        self.client_parameters = client_parameters or ClientParameters()

    async def invoke(self, messages: list[dict]):
        tools = self.tools.copy()
        if self.mcpClient is not None:
            tools_response = await self.mcpClient.list_tools()
            tools.extend(
                [
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description or tool.name,
                            "parameters": tool.input_schema,
                        },
                    }
                    for tool in tools_response.tools
                ]
            )

        async with self.client.chat.completions.stream(
            messages=messages,
            tools=tools,
            **asdict(self.client_parameters),
        ) as stream:
            async for event in stream:
                self.cb({"session_update": "agent_message_chunk", "content": event})
            return await stream.get_final_completion()

    async def execute(self, tool_calls: list[dict]):
        results = []
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            tool_input = json.loads(tool_call.function.arguments)
            result = await self.mcpClient.call_tool(tool_name, tool_input)
            results.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result.content[0].text,
                }
            )
        return results


class WorkerWithMCP(WorkerWithConc):
    def __init__(
        self,
        client: AsyncOpenAI,
        mcpClient: MCPClient,
        client_parameters: ClientParameters | None = None,
        conc: int | None = None,
        max_turns: int | None = None,
    ):
        super().__init__(conc=conc)
        self.client = client
        self.mcpClient = mcpClient
        self.client_parameters = client_parameters
        self.max_turns = max_turns

    def create_session(self) -> BaseSession:
        return SessionWithMCP(
            self.client,
            self.mcpClient,
            client_parameters=self.client_parameters,
            max_turns=self.max_turns,
        )
