import asyncio
from collections.abc import Callable
from typing import Any

from moska.engine import BaseWorker, BaseSession, SessionNotFoundError

class WorkerWithConc(BaseWorker):
    def __init__(self, conc: int | None = None):
        super().__init__()
        self.conc = conc
        self.semaphore = asyncio.Semaphore(conc if conc is not None else float('inf'))
        self.__watch_tasks = {}

    async def __watch_session(self, session: BaseSession):
        await session.ready.wait()
        session.ready.clear()
        session.ready.set()
        self.__watch_tasks.pop(session.session_id)
        self.semaphore.release()

    async def prompt(self, session_id: str, prompt: Any):
        try:
            session = self.sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(session_id)
        
        if not (session.session_id in self.__watch_tasks.keys()):
            await self.semaphore.acquire()
            if not (session.session_id in self.__watch_tasks):
                watch_task = asyncio.create_task(self.__watch_session(session))
                self.__watch_tasks[session.session_id] = watch_task
            session.prompt(prompt)
        else:
            session.prompt(prompt)