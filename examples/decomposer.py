import asyncio

from openai import AsyncOpenAI
from mcp import Client as MCPClient

from moska.engine import BaseSession, BaseWorker
from moska.mcp import weather_mcp
from moska.presets import (
    ClientParameters,
    DecomposerSession,
    print_cb,
    SessionWithMCP,
    Agent,
)


class WeatherWorker(BaseWorker):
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


class DecomposerWorker(BaseWorker):
    def __init__(self, client: AsyncOpenAI, agents: list[Agent]):
        super().__init__()
        self.client = client
        self.agents = agents

    def create_session(self) -> BaseSession:
        client_parameters = ClientParameters(
            model="occ-4b",
            temperature=0.7,
            top_p=0.8,
            presence_penalty=1.5,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        return DecomposerSession(
            self.client,
            agents=self.agents,
            client_parameters=client_parameters,
        )


async def main():
    client = AsyncOpenAI()
    async with MCPClient(weather_mcp) as mcpClient:
        weather_worker = WeatherWorker(client, mcpClient)
        worker = DecomposerWorker(
            client,
            agents=[
                Agent(
                    worker=weather_worker,
                    id="weather",
                    description="A weather agent that can get the weather in a given location",
                )
            ],
        )

        await worker.initialize(print_cb)

        session = await worker.new_session()

        await worker.prompt(
            session_id=session.session_id,
            prompt={"role": "user", "content": "What is the weather in Paris?"},
        )

        await session.end_event.wait()
        session.end_event.clear()

        worker.close()


if __name__ == "__main__":
    asyncio.run(main())
