import asyncio
from types import SimpleNamespace

from moska.engine import BaseSession, BaseWorker

SYSTEM_MESSAGE = {"role": "system", "content": "You are a helpful assistant."}
PARIS_PROMPT = {"role": "user", "content": "What is the weather in Paris?"}
TOKYO_PROMPT = {"role": "user", "content": "Actually, what is the weather in Tokyo?"}
ASSISTANT_REPLY = SimpleNamespace(
    choices=[
        SimpleNamespace(
            message=SimpleNamespace(
                role="assistant",
                content="",
                tool_calls=None,
            )
        )
    ]
)
ASSISTANT_MESSAGE = {
    "role": "assistant",
    "content": "",
    "tool_calls": None,
}


class Session(BaseSession):
    def invoke(self, messages: list[dict]):
        pass

    async def execute(self, tool_calls: list[dict]):
        return []


class Worker(BaseWorker):
    def create_session(self) -> BaseSession:
        return Session()


async def _run_engine_example():
    worker = Worker()
    invoke_calls: list[list[dict]] = []
    updates: list[dict] = []

    async def inv(messages: list[dict]):
        invoke_calls.append(list(messages))
        return ASSISTANT_REPLY

    def cb(x):
        updates.append(x)

    await worker.initialize(cb)

    session = await worker.new_session()
    assert session.session_id
    assert worker.sessions[session.session_id] is session
    session.invoke = inv

    await worker.prompt(
        session_id=session.session_id,
        prompt=PARIS_PROMPT,
    )
    await worker.prompt(
        session_id=session.session_id,
        prompt=TOKYO_PROMPT,
    )

    await session.end_event.wait()
    session.end_event.clear()

    assert invoke_calls == [[SYSTEM_MESSAGE, PARIS_PROMPT, TOKYO_PROMPT]]
    assert updates == [
        {
            "session_id": session.session_id,
            "update": {
                "session_update": "agent_message_chunk",
                "content": ASSISTANT_REPLY,
            },
        }
    ]
    assert session.history == [
        SYSTEM_MESSAGE,
        PARIS_PROMPT,
        TOKYO_PROMPT,
        ASSISTANT_MESSAGE,
    ]

    worker.close()
    assert worker.sessions == {}


def test_engine_example_flow():
    asyncio.run(_run_engine_example())
