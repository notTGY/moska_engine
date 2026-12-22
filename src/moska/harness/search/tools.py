import inspect
import json

SEARCH_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "find",
            "description": (
                "Find matching lines in a page returned by search.\n\n"
                "Returns up to 16 matching lines with line numbers and their text.\n"
                "Use open for surrounding context. Invalid or timed-out patterns return\n"
                "feedback; simplify or correct the pattern and retry."
            ),
            "parameters": {
                "type": "object",
                "title": "findArguments",
                "required": ["url", "pattern"],
                "properties": {
                    "pattern": {
                        "type": "string",
                        "title": "Pattern",
                        "description": (
                            "Regular expression matched within each line, case-insensitive. "
                            "Plain text matches substrings; use A|B for alternatives and \\bword\\b "
                            "for whole words. Escape metacharacters for literal matching, e.g. 3\\.14. "
                            "Do not wrap the pattern in /.../."
                        ),
                    },
                    "url": {
                        "type": "string",
                        "title": "Url",
                        "description": "Page URL returned by search in this session.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": (
                "Submit the final answer and its supporting evidence.\n\n"
                "A valid submission ends the session; invalid submissions return feedback\n"
                "for correction."
            ),
            "parameters": {
                "type": "object",
                "title": "finishArguments",
                "required": ["answer", "sources"],
                "properties": {
                    "answer": {
                        "type": "string",
                        "title": "Answer",
                        "description": (
                            "Direct, consistent answer supported by retrieved evidence. "
                            "If evidence is insufficient, explain what remains unknown."
                        ),
                    },
                    "sources": {
                        "type": "array",
                        "title": "Sources",
                        "items": {"type": "string"},
                        "description": (
                            "URLs of pages whose content supports the answer, including intermediate "
                            "facts needed to derive it. Rank by relevance, include each URL once, "
                            "and exclude pages that did not contribute supporting evidence. "
                            "Use only URLs returned by retrieval tools in this session. "
                            "Use an empty list if no supporting evidence was found."
                        ),
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open",
            "description": (
                "Read up to 16 lines from a page returned by search, starting at loc.\n\n"
                "Choose any starting line to inspect a passage or continue reading."
            ),
            "parameters": {
                "type": "object",
                "title": "openArguments",
                "required": ["url"],
                "properties": {
                    "loc": {
                        "anyOf": [{"type": "integer"}, {"type": "null"}],
                        "default": None,
                        "title": "Loc",
                        "description": "Zero-based starting line. Omit or use null to start at line 0.",
                    },
                    "url": {
                        "type": "string",
                        "title": "Url",
                        "description": "Page URL returned by search in this session.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": (
                "Search the corpus. Returns up to 5 relevant pages with URLs, titles, and snippets.\n\n"
                "Use open or find to inspect the supporting evidence."
            ),
            "parameters": {
                "type": "object",
                "title": "searchArguments",
                "required": ["query"],
                "properties": {
                    "query": {
                        "type": "string",
                        "title": "Query",
                        "description": "Search query.",
                    }
                },
            },
        },
    },
]


def canonical_tools(tools: list[dict]) -> list[dict]:
    schemas = json.loads(json.dumps(tools, sort_keys=True, ensure_ascii=False))
    for schema in schemas:
        schema["function"]["description"] = inspect.cleandoc(
            schema["function"]["description"]
        )
    return schemas


SEARCH_TOOLS = canonical_tools(SEARCH_TOOLS)


def page_url_key(url: str) -> str:
    """Ignore trailing path slashes while preserving query and fragment verbatim."""
    prefix, fragment_separator, fragment = url.partition("#")
    path, query_separator, query = prefix.partition("?")
    return path.rstrip("/") + query_separator + query + fragment_separator + fragment


def page_url(pages: dict[str, int], url: str) -> str | None:
    """Resolve a submitted URL to its session URL, ignoring trailing slashes."""
    if url in pages:
        return url
    stripped = page_url_key(url)
    for session_url in pages:
        if page_url_key(session_url) == stripped:
            return session_url
    return None
