import asyncio

from mcp import Client as MCPClient
from openai import AsyncOpenAI

from moska.engine import BaseSession, BaseWorker
from moska.mcp.weather import mcp
from moska.presets import SessionWithMCP, ClientParameters


class Worker(BaseWorker):
    def __init__(self, client: AsyncOpenAI, mcpClient: MCPClient):
        super().__init__()
        self.client = client
        self.mcpClient = mcpClient

    def create_session(self) -> BaseSession:
        client_parameters = ClientParameters(
            model="occ-4b",
            temperature=0.7,
            top_p=0.8,
            presence_penalty=1.5,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        return SessionWithMCP(
            self.client,
            self.mcpClient,
            client_parameters=client_parameters,
        )


async def main():
    client = AsyncOpenAI()
    async with MCPClient(mcp) as mcpClient:
        worker = Worker(client, mcpClient)

        def cb(x):
            if "session_update" in x and x["session_update"] == "agent_message_chunk":
                event = x["content"]
                if event.type == "content.delta":
                    print(f"\033[96m{event.delta}\033[0m", end="", flush=True)
                elif event.type == "content.done":
                    print()
                    print()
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
            prompt={
                "role": "user",
                "content": "Actually, what is the weather in Tokyo?",
            },
        )

        await session.end_event.wait()
        session.end_event.clear()

        worker.close()


if __name__ == "__main__":
    asyncio.run(main())
