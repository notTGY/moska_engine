import asyncio

from moska.engine import BaseWorker, BaseSession

from openai import AsyncOpenAI
from mcp import Client as MCPClient

from moska.mcp.weather import mcp


class Session(BaseSession):
    def __init__(self, client: AsyncOpenAI, mcpClient: MCPClient):
        super().__init__()
        self.client = client
        self.mcpClient = mcpClient

    async def invoke(self, messages: list[dict]):
        tools = await self.mcpClient.list_tools()
        print(tools)

        async with self.client.chat.completions.stream(
            messages=messages,
            model="occ-4b",
            temperature=0.7,
            top_p=0.8,
            tools=[{
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or tool.name,
                    "parameters": tool.input_schema,
                },
            }
            for tool in tools.tools],
            presence_penalty=1.5,
            extra_body={
                "chat_template_kwargs": {"enable_thinking": False},
            },
        ) as stream:
            print("stream created")
            async for event in stream:
                self.cb({'session_update': 'agent_message_chunk', 'content': event})
            print()
            print()
            return await stream.get_final_completion()
    
    async def execute(self, tool_calls: list[dict]):
        for tool_call in tool_calls:
            tool_name = tool_call["name"]
            tool_input = tool_call["arguments"]
            result = await self.mcpClient.call_tool(tool_name, tool_input)
            print(result)

class Worker(BaseWorker):
    def __init__(self, client: AsyncOpenAI, mcpClient: MCPClient):
        super().__init__()
        self.client = client
        self.mcpClient = mcpClient

    def create_session(self) -> BaseSession:
        return Session(self.client, self.mcpClient)


async def main():
    client = AsyncOpenAI()
    async with MCPClient(mcp) as mcpClient:
        worker = Worker(client, mcpClient)

        def cb(x):
            if "session_update" in x and x["session_update"] == "agent_message_chunk":
                event = x["content"]
                if event.type == "content.delta":
                    print(event.delta, end="", flush=True)
            else:
                print("From worker:", x)

        await worker.initialize(cb)

        session = await worker.new_session()

        await worker.prompt(
            session_id=session.session_id,
            prompt={"role": "user", "content": "What is the weather in Paris?"},
        )

        await worker.prompt(
            session_id=session.session_id,
            prompt={"role": "user", "content": "Actually, what is the weather in Tokyo?"},
        )

        await session.end_event.wait()
        session.end_event.clear()

        worker.close()


if __name__ == "__main__":
    asyncio.run(main())
