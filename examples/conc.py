import asyncio

from openai import AsyncOpenAI

from moska.engine import BaseSession
from moska.presets import WorkerWithConc, print_cb


class Session(BaseSession):
    def __init__(self, client: AsyncOpenAI):
        super().__init__()
        self.client = client

    async def invoke(self, messages: list[dict]):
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
            async for event in stream:
                self.cb({"session_update": "agent_message_chunk", "content": event})
            return await stream.get_final_completion()


class Worker(WorkerWithConc):
    def __init__(self, client: AsyncOpenAI):
        super().__init__(conc=1)
        self.client = client

    def create_session(self) -> BaseSession:
        return Session(self.client)


async def main():
    client = AsyncOpenAI()
    worker = Worker(client)

    await worker.initialize(print_cb)

    session1 = await worker.new_session()
    session2 = await worker.new_session()

    await worker.prompt(
        session_id=session1.session_id,
        prompt={"role": "user", "content": "What is the weather in Paris?"},
    )

    await worker.prompt(
        session_id=session2.session_id,
        prompt={"role": "user", "content": "What is the weather in Tokyo?"},
    )

    await asyncio.gather(
        session1.ready.wait(),
        session2.ready.wait(),
    )
    session1.ready.clear()
    session2.ready.clear()

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
