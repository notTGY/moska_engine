import json

from mcp import Client as MCPClient
from openai import AsyncOpenAI

from moska.engine import BaseSession


class SessionWithMCP(BaseSession):
    def __init__(
        self,
        client: AsyncOpenAI,
        mcpClient: MCPClient,
        model: str = "gpt-4o",
        temperature=None,
        top_p=None,
        presence_penalty=None,
        extra_body=None,
    ):
        super().__init__()
        self.model = model
        self.client = client
        self.mcpClient = mcpClient

        self.temperature = temperature
        self.top_p = top_p
        self.presence_penalty = presence_penalty
        self.extra_body = extra_body

    async def invoke(self, messages: list[dict]):
        tools_response = await self.mcpClient.list_tools()
        tools = [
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

        async with self.client.chat.completions.stream(
            messages=messages,
            model=self.model,
            temperature=self.temperature,
            top_p=self.top_p,
            tools=tools,
            presence_penalty=self.presence_penalty,
            extra_body=self.extra_body,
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
