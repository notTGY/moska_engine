import asyncio
import os
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout

import httpx2

_API = "https://api.keenable.ai"
_TITLE = "moska-search-harness"
_PATTERN_TIMEOUT_SECONDS = 1.0


def _plain_to_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _match_lines(lines: list[str], pattern: str, max_matches: int) -> dict:
    compiled = re.compile(pattern, re.IGNORECASE)
    matches = []
    total = 0
    for index, line in enumerate(lines):
        if compiled.search(line):
            total += 1
            if len(matches) < max_matches:
                matches.append({"line": index, "text": line})
    return {"matches": matches, "total_matches": total}


class KeenableBackend:
    def __init__(self):
        self._next_id = 1
        self._pages: dict[int, dict] = {}
        key = os.environ.get("KEENABLE_API_KEY")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-API-Key"] = key
            self._search_path = "/v1/search"
            self._fetch_path = "/v1/fetch"
        else:
            headers["X-Keenable-Title"] = _TITLE
            self._search_path = "/v1/search/public"
            self._fetch_path = "/v1/fetch/public"
        self._client = httpx2.AsyncClient(
            base_url=_API, timeout=20.0, headers=headers
        )

    def reset(self) -> None:
        self._next_id = 1
        self._pages = {}

    async def search(self, query: str, limit: int) -> list[dict]:
        try:
            response = await self._client.post(
                self._search_path,
                json={
                    "query": query,
                    "max_results": max(1, min(limit, 50)),
                    "snippet_max_length": 500,
                    "disable_cards": True,
                },
            )
            response.raise_for_status()
            hits = response.json().get("results") or []
        except (httpx2.HTTPError, ValueError):
            hits = []
        results = []
        for hit in hits:
            url = hit.get("url")
            if not url:
                continue
            page_id = self._next_id
            self._next_id += 1
            self._pages[page_id] = {"url": url, "lines": None}
            results.append(
                {
                    "page_id": page_id,
                    "url": url,
                    "title": hit.get("title") or "",
                    "snippet": (hit.get("snippet") or "")[:500],
                }
            )
        return results

    async def open(self, page_id: int, loc: int, num_lines: int) -> dict:
        lines = await self._lines(page_id)
        if isinstance(lines, dict):
            return lines
        start = max(loc, 0)
        visible = lines[start : start + num_lines]
        return {
            "lines": "\n".join(visible),
            "loc": start,
            "num_lines": len(visible),
            "total_lines_on_page": len(lines),
            "truncated": start + len(visible) < len(lines),
        }

    async def find(self, page_id: int, pattern: str, max_matches: int) -> dict:
        lines = await self._lines(page_id)
        if isinstance(lines, dict):
            return lines
        try:
            re.compile(pattern)
        except re.error as error:
            return {
                "success": False,
                "error": "invalid_pattern",
                "message": str(error),
            }
        try:
            return await asyncio.to_thread(
                self._match_with_timeout, lines, pattern, max_matches
            )
        except FuturesTimeout:
            return {"success": False, "error": "pattern_timeout"}

    def _match_with_timeout(
        self, lines: list[str], pattern: str, max_matches: int
    ) -> dict:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_match_lines, lines, pattern, max_matches)
            return future.result(timeout=_PATTERN_TIMEOUT_SECONDS)

    async def _lines(self, page_id: int) -> list[str] | dict:
        page = self._pages.get(page_id)
        if page is None:
            return {
                "success": False,
                "error": "page_not_found",
                "message": f"Unknown page_id {page_id}.",
            }
        if page["lines"] is not None:
            return page["lines"]
        lines = await self._fetch_lines(page["url"])
        if isinstance(lines, dict):
            return lines
        page["lines"] = lines
        return lines

    async def _fetch_lines(self, url: str) -> list[str] | dict:
        try:
            response = await self._client.post(
                self._fetch_path, json={"urls": [url]}
            )
            response.raise_for_status()
            page = (response.json().get("results") or [{}])[0]
        except (httpx2.HTTPError, ValueError) as error:
            return {
                "success": False,
                "error": "fetch_failed",
                "message": f"{type(error).__name__}: {error}".strip(": "),
            }
        error = page.get("error")
        content = page.get("content")
        if error or not content:
            message = ""
            if isinstance(error, dict):
                message = error.get("message") or error.get("code") or ""
            elif error:
                message = str(error)
            return {
                "success": False,
                "error": "fetch_failed",
                "message": message or "empty page",
            }
        return _plain_to_lines(str(content))
