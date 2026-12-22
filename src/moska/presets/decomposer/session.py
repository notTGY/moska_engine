import json
import uuid
from dataclasses import asdict, dataclass
from types import SimpleNamespace

from mcp import Client as MCPClient
from mcp.types import CallToolResult, TextContent
from openai import AsyncOpenAI

from moska.presets.session_with_mcp import ClientParameters, SessionWithMCP
from .prompts import SYSTEM_PROMPT, NEW_TOOL_DESCRIPTION, SEND_TOOL_DESCRIPTION


class DecomposerSession(SessionWithMCP):
    def __init__(
        self,
        client: AsyncOpenAI,
        mcpClient: MCPClient | None = None,
        client_parameters: ClientParameters | None = None,
    ):
        super().__init__(
            client=client, mcpClient=mcpClient, client_parameters=client_parameters
        )
        agent_types = [
            SimpleNamespace(
                id="weather",
                description="A weather agent that can get the weather in a given location",
            ),
            SimpleNamespace(
                id="calculator",
                description="A calculator agent that can perform calculations",
            ),
        ]
        available_agent_types = [
            f"| {agent_type.id} | {agent_type.description} |"
            for agent_type in agent_types
        ]
        self.history = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.format(
                    available_agent_types=available_agent_types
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

    async def new(self, tool_input: dict):
        return CallToolResult(
            content=[
                TextContent(
                    type="text", text=json.dumps({"session_id": str(uuid.uuid4())})
                )
            ],
        )

    async def send(self, tool_input: dict):
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps({"message": "success"}))],
        )

    async def execute(self, tool_calls: list[dict]):
        results = []
        for tool_call in tool_calls:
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
        return results


class DecomposerSessionNonStreaming(DecomposerSession):
    async def invoke(self, messages: list[dict]):
        completion = await self.client.chat.completions.create(
            messages=messages,
            tools=self.tools,
            **asdict(self.client_parameters),
        )
        content = completion.choices[0].message.content
        if content:
            self.cb(
                {
                    "session_update": "agent_message_chunk",
                    "content": SimpleNamespace(type="content.delta", delta=content),
                }
            )
        self.cb(
            {
                "session_update": "agent_message_chunk",
                "content": SimpleNamespace(type="content.done", content=content),
            }
        )
        return completion
