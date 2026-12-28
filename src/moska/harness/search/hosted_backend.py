import json
import os
import httpx


# search  curl -sS "$HOSTED_SEARCH_URL/search" \
#             -H "Authorization: Bearer $HOSTED_SEARCH_API_KEY" \
#             -H 'Content-Type: application/json' \
#             -d '{"query":"Eiffel Tower height","limit":3,"source":"browsecomp_plus"}'
#
#   fetch   -d '{"page_id":123,"source":"browsecomp_plus"}'          -> full page text
#   open    -d '{"page_id":123,"loc":0,"num_lines":40}'        -> a line range
#   find    -d '{"page_id":123,"pattern":"height","max_matches":5}'
#   health  curl -sS "$HOSTED_SEARCH_URL/health"                 -> needs the key too


async def request(endpoint, payload):
    try:
        async with httpx.AsyncClient(timeout=120, trust_env=False) as client:
            response = await client.post(
                os.environ["HOSTED_SEARCH_URL"].rstrip("/") + endpoint,
                json={**payload, "source": "browsecomp_plus"},
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as error:
        raise


@tool
async def search(query: str, runtime: ToolRuntime, limit: int = 5) -> Command:
    """Search the BrowseComp-Plus corpus. Returns URLs, titles and snippets."""
    hits = (await request("/search", {"query": query, "limit": limit}))["results"]
    pages = {hit["url"]: hit["page_id"] for hit in hits}
    content = {"results": [{key: hit[key] for key in ("url", "title", "snippet")} for hit in hits]}
    return Command(update={"pages": pages, "messages": [
        ToolMessage(content=json.dumps(content), tool_call_id=runtime.tool_call_id)
    ]})


@tool
async def fetch(url: str, runtime: ToolRuntime) -> dict:
    """Fetch the body of a URL returned by this agent's searches."""
    pages = runtime.state.get("pages", {})
    if url not in pages:
        return {"error": "url_not_in_session", "message": "Search for this URL first."}
    return await request("/fetch", {"page_id": pages[url]})


class HostedBackend:
    def __init__(self, url: str):
        self.url = url

    async def search(self, query: str, limit: int = 5) -> list[dict]:
        return await request("/search", {"query": query, "limit": limit})

    async def fetch(self, url: str) -> dict:
        return await request("/fetch", {"url": url})