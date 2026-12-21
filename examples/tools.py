import asyncio

from moska.engine import BaseWorker, BaseSession

from openai import AsyncOpenAI
from mcp import Client

from examples.mcp.add import mcp


class Session(BaseSession):
    def __init__(self, client: AsyncOpenAI):
        super().__init__()
        self.client = client

    async def invoke(self, messages: list[dict]):
        async with Client(mcp) as client:
            tools = await client.get_tools()
            print(tools)

        async with self.client.chat.completions.stream(
            messages=messages,
            model="occ-4b",
            temperature=0.7,
            top_p=0.8,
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

class Worker(BaseWorker):
    def __init__(self, client: AsyncOpenAI):
        super().__init__()
        self.client = client

    def create_session(self) -> BaseSession:
        return Session(self.client)


async def main():
    client = AsyncOpenAI()
    worker = Worker(client)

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
