from typing import Any

from moska.engine import BaseSession
from moska.presets.worker_with_conc import WorkerWithConc


class ACPSession(BaseSession):
    def __init__(
        self,
        agent_path: str,
        agent_args: list[str] = [],
        agent_env: dict[str, str] = {},
        agent_cwd: str = ".",
    ):
        super().__init__()
        self.agent_path = agent_path

    async def prompt(self, prompt: Any):
        pass


class ACPWorker(WorkerWithConc):
    def __init__(
        self,
        conc: int | None = None,
    ):
        super().__init__(conc=conc)

    def create_session(self) -> BaseSession:
        return ACPSession(
            agent_path=self.agent_path,
            agent_args=self.agent_args,
            agent_env=self.agent_env,
            agent_cwd=self.agent_cwd,
        )
