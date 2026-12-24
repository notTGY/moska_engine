import asyncio

from openai import AsyncOpenAI

from moska.harness.search import KeenableBackend, SearchWorker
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
    search_worker = SearchWorker(
        client,
        backend=KeenableBackend(),
        client_parameters=ClientParameters(
            model="occ-4b",
            temperature=1.0,
            top_p=0.95,
            presence_penalty=0.0,
            max_tokens=16384,
            extra_body={
                "top_k": 20,
                "min_p": 0.0,
                "repetition_penalty": 1.0,
                "chat_template_kwargs": {"enable_thinking": True},
            },
        ),
    )
    worker = DecomposerWorker(
        client,
        agents=[
            Agent(
                worker=search_worker,
                id="researcher",
                description="A researcher agent that can search the web for information",
            )
        ],
        client_parameters=client_parameters,
    )

    await worker.initialize(print_cb)

    session = await worker.new_session()

    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "How tall is the Eiffel Tower?"},
    )

    await session.end_event.wait()
    session.end_event.clear()

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
