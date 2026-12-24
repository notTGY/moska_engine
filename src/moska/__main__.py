import asyncio
import logging
import sys

from acp import run_agent
from openai import AsyncOpenAI

from moska.acp import ACPWrapper
from moska.presets import ACPWorker, Agent, ClientParameters, DecomposerWorker


def _build_agent() -> ACPWrapper:
    client = AsyncOpenAI()
    client_parameters = ClientParameters(
        model="occ-4b",
        temperature=0.7,
        top_p=0.8,
        presence_penalty=1.5,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    worker = DecomposerWorker(
        client,
        agents=[
            Agent(
                worker=ACPWorker(),
                id="opencode",
                description="A coding agent that can work in the current workspace",
            )
        ],
        client_parameters=client_parameters,
    )
    return ACPWrapper(worker)


async def _run() -> None:
    agent = _build_agent()
    try:
        await run_agent(agent)
    finally:
        agent.close()


def main() -> None:
    logging.basicConfig(stream=sys.stderr)
    asyncio.run(_run())


if __name__ == "__main__":
    main()
