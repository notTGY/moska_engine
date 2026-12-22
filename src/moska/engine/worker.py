from abc import abstractmethod
from collections.abc import Callable
from typing import Any

from .session import BaseSession


def default_callback(*values: Any, **kwargs: Any) -> None:
    raise NotImplementedError("callback must be set")


class WorkerAlreadyRunningError(Exception):
    def __init__(self):
        super().__init__("Worker is already running")


class WorkerNotRunningError(Exception):
    def __init__(self):
        super().__init__("Worker is not running")


class SessionNotFoundError(Exception):
    def __init__(self, session_id: str):
        self.session_id = session_id
        super().__init__(f"Session {session_id} not found")


class BaseWorker:
    def __init__(self):
        self.sessions = {}
        self.__running = False
        self.cb = default_callback

    async def initialize(self, cb: Callable[[dict], None]):
        if self.__running:
            raise WorkerAlreadyRunningError()
        self.__running = True
        self.cb = cb
        return {"success": True}

    @abstractmethod
    def create_session(self) -> BaseSession:
        return BaseSession()

    async def new_session(self) -> BaseSession:
        if not self.__running:
            raise WorkerNotRunningError()
        session = self.create_session()
        session.cb = self.cb
        self.sessions[session.session_id] = session
        return session

    async def prompt(self, session_id: str, prompt: Any):
        try:
            session = self.sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(session_id)
        session.prompt(prompt)

    def close(self):
        for session in self.sessions.values():
            session.close()
        self.sessions = {}
        self.__running = False
