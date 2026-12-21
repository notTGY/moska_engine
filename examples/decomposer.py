import asyncio

from openai import AsyncOpenAI

from moska.engine import BaseSession, BaseWorker
from moska.presets import DecomposerSession, DecomposerSessionNonStreaming, ClientParameters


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

    def cb(x):
        if "session_update" in x and x["session_update"] == "agent_message_chunk":
            event = x["content"]
            if event.type == "content.delta":
                print(f"\033[96m{event.delta}\033[0m", end="", flush=True)
            elif event.type == "content.done":
                print()
                print()
        elif "update" in x and x["update"]["session_update"] == "tool_results":
            print("\033[35mTool result:", x["update"]["content"], "\033[0m")
        else:
            print("\033[33mFrom worker:", x, "\033[0m")

    await worker.initialize(cb)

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
