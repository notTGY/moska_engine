import asyncio

from mcp import Client as MCPClient
from openai import AsyncOpenAI

from moska.mcp import weather_mcp
from moska.presets import (
    Agent,
    ClientParameters,
    DecomposerWorker,
    WorkerWithMCP,
    print_cb,
)


async def main():
    client = AsyncOpenAI()
    client_parameters = ClientParameters(
        model="occ-4b",
        temperature=0.7,
        top_p=0.8,
        presence_penalty=1.5,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    async with MCPClient(weather_mcp) as weather_mcp_client:
        weather_worker = WorkerWithMCP(
            client, weather_mcp_client, client_parameters=client_parameters
        )
        worker = DecomposerWorker(
            client,
            agents=[
                Agent(
                    worker=weather_worker,
                    id="weather",
                    description="A weather agent that can get the weather in a given location",
                )
            ],
            client_parameters=client_parameters,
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
