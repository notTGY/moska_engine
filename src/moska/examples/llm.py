import asyncio

from moska.engine import Worker

from openai import AsyncOpenAI


async def main():
    client = AsyncOpenAI()

    worker = Worker()

    async def inv(messages: list[dict]):
        async with client.responses.stream(
            input=messages,
            model="occ-4b",
        ) as stream:
            async for event in stream:
                if event.type == "response.output_text.delta":
                    print(event.delta, end="", flush=True)
            return await stream.get_final_response()

    def cb(x):
        print("From worker:", x)

    await worker.initialize(cb)

    session = await worker.new_session()
    print(session)

    session.invoke = inv
    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "What is the weather in Paris?"},
    )
    print(session)

    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "Actually, what is the weather in Tokyo?"},
    )
    print(session)

    await asyncio.sleep(0)
    await session.end_event.wait()
    session.end_event.clear()
    print(session)

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
