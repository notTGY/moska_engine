import asyncio

from moska.presets import ACPWorker, print_cb


async def main():
    worker = ACPWorker()

    await worker.initialize(print_cb)

    session = await worker.new_session()

    await worker.prompt(
        session_id=session.session_id,
        prompt={"role": "user", "content": "What is the weather in Paris?"},
    )

    await session.ready.wait()
    session.ready.clear()

    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
