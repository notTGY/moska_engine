import asyncio
from collections.abc import Callable
from typing import Any

from moska.engine import BaseWorker, BaseSession, SessionNotFoundError

class WorkerWithConc(BaseWorker):
    def __init__(self, conc: int | None = None):
        super().__init__()
        self.conc = conc
        self._semaphore = asyncio.Semaphore(conc if conc is not None else float('inf'))
        self._watch_tasks = {}

    async def _watch_session(self, session: BaseSession):
        await session.ready.wait()
        session.ready.clear()
        session.ready.set()
        self._watch_tasks.pop(session.session_id)
        self._semaphore.release()

    async def prompt(self, session_id: str, prompt: Any):
        try:
            session = self.sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(session_id)
        
        if not (session.session_id in self._watch_tasks.keys()):
            await self._semaphore.acquire()
            if not (session.session_id in self._watch_tasks):
                watch_task = asyncio.create_task(self._watch_session(session))
                self._watch_tasks[session.session_id] = watch_task
            session.prompt(prompt)
        else:
            session.prompt(prompt)