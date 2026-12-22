import asyncio

from openai import AsyncOpenAI

from moska.engine import BaseSession, BaseWorker
from moska.presets import (
    DecomposerSession,
    DecomposerSessionNonStreaming,
    ClientParameters,
    print_cb,
)


class Worker(BaseWorker):
    def __init__(self, client: AsyncOpenAI):
        super().__init__()
        self.client = client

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
            client_parameters=client_parameters,
        )


async def main():
    client = AsyncOpenAI()
    worker = Worker(client)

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
