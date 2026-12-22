import asyncio
import html
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from html.parser import HTMLParser

import httpx2
from ddgs import DDGS
from ddgs.exceptions import DDGSException

_BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "section",
    "article",
    "header",
    "footer",
    "blockquote",
    "pre",
    "table",
    "ul",
    "ol",
}
_SKIP_TAGS = {"script", "style", "noscript"}
_USER_AGENT = "moska-search-harness/0.1 (local research)"
_PATTERN_TIMEOUT_SECONDS = 1.0
_MAX_PAGE_BYTES = 2_000_000


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    def lines(self) -> list[str]:
        text = "".join(self._parts)
        return [line.strip() for line in text.splitlines() if line.strip()]


def _html_to_lines(html: str) -> list[str]:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return parser.lines()


def _plain_to_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _absolute_http_url(url: str | None) -> str | None:
    if not url:
        return None
    if url.startswith(("http://", "https://")):
        return url
    return None


def _collect_hits(
    raw_hits: list[dict], results: list[dict], seen: set[str], limit: int
) -> None:
    for hit in raw_hits:
        url = _absolute_http_url(hit.get("href") or hit.get("url"))
        if url is None or url in seen:
            continue
        seen.add(url)
        results.append(
            {
                "url": url,
                "title": hit.get("title") or "",
                "snippet": (hit.get("body") or hit.get("snippet") or "")[:500],
            }
        )
        if len(results) >= limit:
            return


def _search_backend(client: DDGS, query: str, limit: int, backend: str) -> list[dict]:
    try:
        return client.text(query, max_results=limit, backend=backend)
    except DDGSException:
        return []


def _merge_hits(hits: list[dict], extra: list[dict], limit: int) -> list[dict]:
    seen = {hit["url"] for hit in hits}
    merged = list(hits)
    for hit in extra:
        if hit["url"] not in seen:
            merged.append(hit)
            seen.add(hit["url"])
        if len(merged) >= limit:
            break
    return merged


def _search_sync(query: str, limit: int, backends: tuple[str, ...]) -> list[dict]:
    client = DDGS(timeout=15)
    results: list[dict] = []
    seen: set[str] = set()
    for backend in backends:
        _collect_hits(
            _search_backend(client, query, limit, backend), results, seen, limit
        )
        if len(results) >= limit:
            break
    return results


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


class DuckDuckGoBackend:
    def __init__(self):
        self._next_id = 1
        self._pages: dict[int, dict] = {}
        self._backends = ["duckduckgo", "auto", "yahoo"]
        self._client = httpx2.AsyncClient(
            follow_redirects=True,
            timeout=20.0,
            headers={"User-Agent": _USER_AGENT},
        )

    def reset(self) -> None:
        self._next_id = 1
        self._pages = {}

    async def search(self, query: str, limit: int) -> list[dict]:
        hits: list[dict] = []
        try:
            if "duckduckgo" in self._backends:
                hits = await asyncio.to_thread(
                    _search_sync, query, limit, ("duckduckgo",)
                )
                if not hits:
                    self._backends = [
                        backend
                        for backend in self._backends
                        if backend != "duckduckgo"
                    ]
            if len(hits) < limit:
                extra = await asyncio.to_thread(
                    _search_sync,
                    query,
                    limit,
                    tuple(
                        backend
                        for backend in self._backends
                        if backend != "duckduckgo"
                    ),
                )
                hits = _merge_hits(hits, extra, limit)
            if len(hits) < limit:
                wiki = await self._wikipedia_search(query, limit)
                hits = _merge_hits(hits, wiki, limit)
        except (DDGSException, httpx2.HTTPError, OSError):
            pass
        results = []
        for hit in hits:
            page_id = self._next_id
            self._next_id += 1
            self._pages[page_id] = {"url": hit["url"], "lines": None}
            results.append({"page_id": page_id, **hit})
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
            extracted = await asyncio.to_thread(self._extract_lines, page["url"])
            if extracted is None:
                return lines
            lines = extracted
        page["lines"] = lines
        return lines

    async def _fetch_lines(self, url: str) -> list[str] | dict:
        try:
            response = await self._client.get(url)
            response.raise_for_status()
        except httpx2.HTTPError as error:
            return {
                "success": False,
                "error": "fetch_failed",
                "message": f"{type(error).__name__}: {error}".strip(": "),
            }
        content = response.content[:_MAX_PAGE_BYTES]
        content_type = response.headers.get("content-type", "")
        text = content.decode(response.encoding or "utf-8", errors="replace")
        if "html" in content_type or text.lstrip().startswith("<"):
            return _html_to_lines(text)
        return _plain_to_lines(text)

    async def _wikipedia_search(self, query: str, limit: int) -> list[dict]:
        try:
            response = await self._client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": limit,
                    "format": "json",
                },
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx2.HTTPError, ValueError):
            return []
        results = []
        for hit in payload.get("query", {}).get("search", []):
            title = hit.get("title") or ""
            if not title:
                continue
            slug = title.replace(" ", "_")
            snippet = html.unescape(
                (hit.get("snippet") or "")
                .replace('<span class="searchmatch">', "")
                .replace("</span>", "")
            )
            results.append(
                {
                    "url": f"https://en.wikipedia.org/wiki/{slug}",
                    "title": title,
                    "snippet": snippet[:500],
                }
            )
        return results

    def _extract_lines(self, url: str) -> list[str] | None:
        try:
            extracted = DDGS(timeout=15).extract(url, fmt="text_plain")
        except DDGSException:
            return None
        content = extracted.get("content")
        if not content:
            return None
        if isinstance(content, bytes):
            content = content.decode("utf-8", errors="replace")
        return _plain_to_lines(str(content))
