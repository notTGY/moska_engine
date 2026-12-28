import asyncio
import json
from pathlib import Path

from openai import AsyncOpenAI

from evals.browsecomp_plus import Judge
from moska.harness.search import HostedBackend, SearchWorker
from moska.presets import (
    Agent,
    ClientParameters,
    DecomposerSession,
    DecomposerWorker,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def cb(x):
    pass


async def load_tasks(N: int | None = None, k: int = 1):
    task_file = REPO_ROOT / "artifacts/browsecomp_plus/tasks.jsonl"
    try:
        with task_file.open("r") as f:
            tasks = [json.loads(line) for line in f]
            if N is not None:
                tasks = tasks[:N]
            if k > 1:
                # cache safely put same task k times
                tasks = [task for task in tasks for _ in range(k)]
    except FileNotFoundError:
        raise FileNotFoundError(f"Task file not found: {task_file}")
    return tasks


async def main():
    client = AsyncOpenAI()
    judge = Judge()

    client_parameters = ClientParameters(
        model="occ-4b",
        temperature=0.7,
        top_p=0.8,
        presence_penalty=1.5,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    search_worker = SearchWorker(
        client,
        backend=HostedBackend(conc=512),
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
        run_budget_s=15 * 60.0,
        conc=512,
    )

    await worker.initialize(cb)

    async def run_job(session: DecomposerSession, task: dict[str, str]):
        await session.end_event.wait()
        session.end_event.clear()
        final_output = session.history[-1]["content"]
        result = await judge.evaluate(task, final_output)
        print(f"Final output: {final_output}")
        print(f"Score: {result['score']} ({result['status']})")

    tasks = await load_tasks(N=1, k=1)
    sessions = []
    jobs = []
    for task in tasks:
        session = await worker.new_session()
        await worker.prompt(
            session_id=session.session_id,
            prompt={"role": "user", "content": task["question"]},
        )
        sessions.append(session)

        jobs.append(run_job(session, task))

    await asyncio.gather(*jobs)
    await judge.aclose()
    worker.close()


if __name__ == "__main__":
    asyncio.run(main())
