import asyncio

from moska.engine import Worker

from openai import AsyncOpenAI


async def main():
    client = AsyncOpenAI()

    worker = Worker()

    async def inv(messages: list[dict]):
        print("inv", messages)
        async with client.responses.stream(
            input=messages,
            model="occ-4b",
            extra_body={
                "chat_template_kwargs": {
                    "enable_thinking": False,
                },
                "temperature":0.7,
                "top_p":0.8,
                "presence_penalty":1.5,
            },
        ) as stream:
            print("stream created")
            async for event in stream:
                if event.type == "response.output_text.delta":
                    print(event.delta, end="", flush=True)
            print()
            print()
            return await stream.get_final_response()

    def cb(x):
        print("From worker:", x)

    await worker.initialize(cb)

    session = await worker.new_session()

    session.invoke = inv
    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "What is the weather in Paris?"},
    )

    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "Actually, what is the weather in Tokyo?"},
    )

    await asyncio.sleep(0)
    await session.end_event.wait()
    session.end_event.clear()

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
