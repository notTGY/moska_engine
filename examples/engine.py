import asyncio

from moska.engine import Worker


async def main():
    worker = Worker()

    async def inv(messages: list[dict]):
        return { "role": "assistant", "content": "" }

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

    await session.end_event.wait()
    session.end_event.clear()
    print(session)

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
