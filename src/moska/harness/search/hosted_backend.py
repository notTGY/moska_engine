import os

import httpx2


class HostedBackend:
    def __init__(self, source: str = "browsecomp_plus", conc: int | None = None):
        self.source = source
        self._client = httpx2.AsyncClient(
            base_url=os.environ["HOSTED_SEARCH_URL"].rstrip("/"),
            timeout=120,
            trust_env=False,
            verify=False,
            headers={
                "Authorization": f"Bearer {os.environ['HOSTED_SEARCH_API_KEY']}",
                "Content-Type": "application/json",
            },
            limits=httpx2.Limits(max_connections=conc),
        )

    def reset(self) -> None:
        return None

    async def search(self, query: str, limit: int) -> list[dict]:
        try:
            payload = await self._post("/search", {"query": query, "limit": limit})
            hits = payload.get("results") or []
        except (httpx2.HTTPError, ValueError, TypeError, AttributeError):
            return []
        results = []
        for hit in hits:
            if not isinstance(hit, dict) or "page_id" not in hit or not hit.get("url"):
                continue
            results.append(
                {
                    "page_id": hit["page_id"],
                    "url": hit["url"],
                    "title": hit.get("title") or "",
                    "snippet": hit.get("snippet") or "",
                }
            )
        return results

    async def open(self, page_id: int, loc: int, num_lines: int) -> dict:
        try:
            return await self._post(
                "/open",
                {"page_id": page_id, "loc": loc, "num_lines": num_lines},
            )
        except (httpx2.HTTPError, ValueError, TypeError) as error:
            return {
                "success": False,
                "error": "fetch_failed",
                "message": f"{type(error).__name__}: {error}".strip(": "),
            }

    async def find(self, page_id: int, pattern: str, max_matches: int) -> dict:
        try:
            return await self._post(
                "/find",
                {"page_id": page_id, "pattern": pattern, "max_matches": max_matches},
            )
        except (httpx2.HTTPError, ValueError, TypeError) as error:
            return {
                "success": False,
                "error": "fetch_failed",
                "message": f"{type(error).__name__}: {error}".strip(": "),
            }

    async def _post(self, endpoint: str, payload: dict) -> dict:
        response = await self._client.post(
            endpoint,
            json={**payload, "source": self.source},
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise TypeError("hosted search response must be a JSON object")
        return body
