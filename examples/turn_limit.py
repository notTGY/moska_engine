import asyncio

from mcp import Client as MCPClient
from openai import AsyncOpenAI

from moska.mcp import weather_mcp
from moska.presets import ClientParameters, WorkerWithMCP, print_cb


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
        worker = WorkerWithMCP(
            client, weather_mcp_client, client_parameters=client_parameters, max_turns=0,
        )

        await worker.initialize(print_cb)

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

        await session.ready.wait()
        session.ready.clear()

        worker.close()


if __name__ == "__main__":
    asyncio.run(main())
