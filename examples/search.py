import asyncio

from openai import AsyncOpenAI

from moska.harness.search import DuckDuckGoBackend, SearchWorker
from moska.presets import ClientParameters, print_cb


async def main():
    client = AsyncOpenAI()
    worker = SearchWorker(
        client,
        backend=DuckDuckGoBackend(),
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

    await worker.initialize(print_cb)
    session = await worker.new_session()
    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "How tall is the Eiffel Tower?"},
    )
    await session.ready.wait()
    session.ready.clear()
    print(session.history[-1]["content"])
    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
