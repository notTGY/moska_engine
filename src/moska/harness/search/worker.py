from openai import AsyncOpenAI

from moska.engine import BaseSession, BaseWorker
from moska.presets.session_with_mcp import ClientParameters

from .backend import SearchBackend
from .duckduckgo import DuckDuckGoBackend
from .session import SearchSession


class SearchWorker(BaseWorker):
    def __init__(
        self,
        client: AsyncOpenAI,
        backend: SearchBackend | None = None,
        client_parameters: ClientParameters | None = None,
        max_turns: int = 64,
        context_limit_tokens: int = 98304,
        loop_repeat_limit: int = 3,
    ):
        super().__init__()
        self.client = client
        self.backend = backend
        self.client_parameters = client_parameters
        self.max_turns = max_turns
        self.context_limit_tokens = context_limit_tokens
        self.loop_repeat_limit = loop_repeat_limit

    def create_session(self) -> BaseSession:
        return SearchSession(
            self.client,
            backend=self.backend or DuckDuckGoBackend(),
            client_parameters=self.client_parameters,
            max_turns=self.max_turns,
            context_limit_tokens=self.context_limit_tokens,
            loop_repeat_limit=self.loop_repeat_limit,
        )
