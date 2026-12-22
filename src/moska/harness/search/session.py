import json
import logging
from copy import deepcopy
from dataclasses import asdict
from typing import Any

from jsonschema import Draft202012Validator
from openai import APIStatusError, AsyncOpenAI

from moska.engine import BaseSession
from moska.presets.session_with_mcp import ClientParameters

from .backend import SearchBackend
from .duckduckgo import DuckDuckGoBackend
from .prompts import (
    FORMAT_ERROR_MESSAGE,
    LAST_TURN_MESSAGE,
    SYSTEM_PROMPT,
    URL_NOT_IN_SESSION_MESSAGE,
)
from .tools import SEARCH_TOOLS, page_url

logger = logging.getLogger(__name__)

_VALIDATORS = {
    tool["function"]["name"]: Draft202012Validator(tool["function"]["parameters"])
    for tool in SEARCH_TOOLS
}


def _tool_call_error(details: list[dict] | None = None) -> str:
    return json.dumps(
        {
            "error": "invalid_tool_call_format",
            **({"details": details} if details is not None else {}),
        }
    )


def _argument_errors(arguments: object, validator: Draft202012Validator) -> list[dict]:
    return [
        {"path": list(error.absolute_path), "message": error.message}
        for error in validator.iter_errors(arguments)
    ]


def _parse_tool_arguments(text: str) -> dict | None:
    try:
        arguments = json.loads(text)
    except json.JSONDecodeError:
        return None
    return arguments if isinstance(arguments, dict) else None


def _tool_call_fields(tool_call: Any) -> tuple[str, str, str]:
    if isinstance(tool_call, dict):
        function = tool_call["function"]
        return tool_call["id"], function["name"], function["arguments"]
    return tool_call.id, tool_call.function.name, tool_call.function.arguments


def _is_context_overflow(error: Exception) -> bool:
    text = str(error).lower()
    return any(
        marker in text
        for marker in (
            "context_length_exceeded",
            "maximum context length",
            "context window",
            "too many tokens",
        )
    )


class SearchSession(BaseSession):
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
        self.backend = backend or DuckDuckGoBackend()
        self.client_parameters = client_parameters or ClientParameters()
        self.max_turns = max_turns
        self.context_limit_tokens = context_limit_tokens
        self.loop_repeat_limit = loop_repeat_limit
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.tools = deepcopy(SEARCH_TOOLS)
        self.pages: dict[str, int] = {}
        self.result: dict[str, Any] | None = None
        self._format_errors = 0
        self._last_tool_call = None
        self._tool_repeat_count = 0
        self._final_attempt = False
        self._prev_usage_tokens: int | None = None
        self._completed_turns = 0

    async def invoke(self, messages: list[dict]):
        params = {
            key: value
            for key, value in asdict(self.client_parameters).items()
            if value is not None
        }
        async with self.client.chat.completions.stream(
            messages=messages,
            tools=self.tools,
            tool_choice="auto",
            **params,
        ) as stream:
            async for event in stream:
                self.cb({"session_update": "agent_message_chunk", "content": event})
            return await stream.get_final_completion()

    async def execute(self, tool_calls: list[dict]):
        results = []
        for tool_call in tool_calls:
            tool_call_id, name, raw_arguments = _tool_call_fields(tool_call)
            arguments = _parse_tool_arguments(raw_arguments) or {}
            content = await self._run_tool(name, arguments)
            results.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": content,
                }
            )
        return results

    def _reset_episode(self) -> None:
        self.pages = {}
        self.result = None
        self._format_errors = 0
        self._last_tool_call = None
        self._tool_repeat_count = 0
        self._final_attempt = False
        self._prev_usage_tokens = None
        self._completed_turns = 0
        self.backend.reset()

    def _append_result_message(self, end_status: str) -> None:
        if self.result is not None and end_status == "completed":
            payload = {
                "answer": self.result["answer"],
                "sources": self.result["sources"],
            }
        else:
            payload = {
                "answer": "" if self.result is None else self.result["answer"],
                "sources": [] if self.result is None else self.result["sources"],
                "end_status": end_status,
            }
        self._messages.append(
            {
                "role": "assistant",
                "content": json.dumps(payload, ensure_ascii=False),
            }
        )

    async def _agent_loop(self):
        self._messages = self.history.copy()
        while True:
            if self._inbox.empty():
                self._on_ready()
                self.history = self._messages
                self._messages = []
                incoming = await self._inbox.get()
                self._messages = self.history.copy()
                self._messages.append(incoming)

            while not self._inbox.empty():
                incoming = self._inbox.get_nowait()
                self._messages.append(incoming)

            self._reset_episode()
            try:
                end_status = await self._run_episode()
            except Exception as error:
                await self._emit(
                    {
                        "session_update": "error",
                        "content": {
                            "type": type(error).__name__,
                            "message": str(error),
                        },
                    }
                )
                logger.exception("Error in search loop for session %s", self.session_id)
                end_status = "failed"
            self._append_result_message(end_status)

    async def _run_episode(self) -> str:
        while True:
            if self._completed_turns >= self.max_turns:
                return "failed" if self.result is None else "completed"
            if self._completed_turns == self.max_turns - 1:
                self._final_attempt = True
                self._messages.append({"role": "user", "content": LAST_TURN_MESSAGE})
            if (
                self._prev_usage_tokens is not None
                and self._prev_usage_tokens >= self.context_limit_tokens
            ):
                return "context_limit"

            try:
                result = await self.invoke(self._messages)
            except APIStatusError as error:
                if _is_context_overflow(error):
                    return "context_limit"
                raise
            except Exception as error:
                if _is_context_overflow(error):
                    return "context_limit"
                raise

            message = result.choices[0].message
            assistant = message.model_dump(exclude_none=True)
            assistant["role"] = "assistant"
            self._messages.append(assistant)
            await self._emit(
                {
                    "session_update": "agent_message_chunk",
                    "content": result,
                }
            )
            usage = result.usage
            self._prev_usage_tokens = None if usage is None else usage.total_tokens
            self._completed_turns += 1

            valid_calls = 0
            tool_results = []
            stop_status = None
            for tool_call in message.tool_calls or []:
                tool_call_id, name, raw_arguments = _tool_call_fields(tool_call)
                arguments = _parse_tool_arguments(raw_arguments)
                validator = _VALIDATORS.get(name)
                if validator is None:
                    errors = [{"path": [], "message": "Unknown tool name."}]
                elif not isinstance(arguments, dict):
                    errors = [
                        {"path": [], "message": "Arguments must be a JSON object."}
                    ]
                else:
                    errors = _argument_errors(arguments, validator)
                if errors:
                    content = _tool_call_error(errors)
                else:
                    valid_calls += 1
                    content, stop_status = await self._admit_and_run(name, arguments)
                tool_result = {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": content,
                }
                self._messages.append(tool_result)
                tool_results.append(tool_result)
                if stop_status is not None:
                    break

            if tool_results:
                await self._emit(
                    {
                        "session_update": "tool_results",
                        "content": tool_results,
                    }
                )
            if stop_status is not None:
                return stop_status
            if valid_calls:
                self._format_errors = 0
                continue
            self._format_errors += 1
            if self._format_errors >= 3:
                return "invalid_tool_call"
            if self._completed_turns >= self.max_turns:
                return "failed"
            self._messages.append({"role": "user", "content": FORMAT_ERROR_MESSAGE})

    async def _admit_and_run(
        self, name: str, arguments: dict
    ) -> tuple[str, str | None]:
        if self._final_attempt and name != "finish":
            return (
                json.dumps(
                    {
                        "error": "finish_required",
                        "message": "Only finish is allowed on the final attempt.",
                    }
                ),
                None,
            )
        key = [name, deepcopy(arguments)]
        if self._last_tool_call == key:
            self._tool_repeat_count += 1
        else:
            self._last_tool_call = key
            self._tool_repeat_count = 1
        if self._tool_repeat_count >= self.loop_repeat_limit:
            return json.dumps({"error": "loop_detected", "rejected": True}), "loop_detected"
        content = await self._run_tool(name, arguments)
        if name == "finish" and json.loads(content).get("success"):
            return content, "completed"
        return content, None

    async def _run_tool(self, name: str, arguments: dict) -> str:
        if name == "search":
            return await self._search(arguments["query"])
        if name == "open":
            return await self._open(arguments["url"], arguments.get("loc"))
        if name == "find":
            return await self._find(arguments["url"], arguments["pattern"])
        if name == "finish":
            return self._finish(arguments["answer"], arguments["sources"])
        return _tool_call_error([{"path": [], "message": "Unknown tool name."}])

    async def _search(self, query: str) -> str:
        try:
            hits = await self.backend.search(query, 5)
        except Exception as error:
            return json.dumps(
                {
                    "success": False,
                    "error": "search_failed",
                    "message": f"{type(error).__name__}: {error}".strip(": "),
                },
                ensure_ascii=False,
            )
        self.pages.update({hit["url"]: hit["page_id"] for hit in hits})
        return json.dumps(
            [{key: hit[key] for key in ("url", "title", "snippet")} for hit in hits],
            ensure_ascii=False,
        )

    def _missing_url(self) -> str:
        return json.dumps(
            {
                "success": False,
                "error": "url_not_in_session",
                "message": URL_NOT_IN_SESSION_MESSAGE,
            }
        )

    async def _open(self, url: str, loc: int | None) -> str:
        resolved = page_url(self.pages, url)
        if resolved is None:
            return self._missing_url()
        result = await self.backend.open(
            self.pages[resolved], 0 if loc is None else loc, 16
        )
        return json.dumps(result, ensure_ascii=False)

    async def _find(self, url: str, pattern: str) -> str:
        resolved = page_url(self.pages, url)
        if resolved is None:
            return self._missing_url()
        result = await self.backend.find(self.pages[resolved], pattern, 16)
        return json.dumps(result, ensure_ascii=False)

    def _finish(self, answer: str, sources: list[str]) -> str:
        self.result = None
        resolved = [page_url(self.pages, url) for url in sources]
        unknown = [url for url, match in zip(sources, resolved) if match is None]
        cited = [match for match in resolved if match is not None]
        checks = [
            (
                bool(answer.strip()),
                "answer",
                "Provide a nonempty answer or explain why evidence is insufficient.",
                None,
            ),
            (
                len(cited) == len(set(cited)),
                "sources",
                "Include each source URL only once.",
                None,
            ),
            (
                not unknown,
                "sources",
                "Use only source URLs returned in this session.",
                unknown,
            ),
        ]
        details = [
            {
                "field": field,
                "message": message,
                **({"urls": urls} if urls else {}),
            }
            for valid, field, message, urls in checks
            if not valid
        ]
        if details:
            return json.dumps(
                {"success": False, "error": "invalid_answer", "details": details}
            )
        self.result = {"answer": answer, "sources": cited}
        return json.dumps({"success": True})
