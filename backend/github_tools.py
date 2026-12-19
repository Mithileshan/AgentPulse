"""Read-only tools for public GitHub repository research."""
import asyncio
import json
import os
import re

import httpx
from langchain_core.tools import tool


def github_client():
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AgentPulse"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    return httpx.AsyncClient(
        base_url="https://api.github.com", headers=headers,
        timeout=8, follow_redirects=False,
    )


MAX_ATTEMPTS = 3          # one initial request plus two retries
RETRY_BACKOFF = 0.1       # seconds, doubled after each failed attempt
TRANSIENT_STATUSES = (502, 503, 504)


async def github_get(path, params=None):
    try:
        async with github_client() as client:
            for attempt in range(MAX_ATTEMPTS):
                last = attempt == MAX_ATTEMPTS - 1
                try:
                    result = await asyncio.wait_for(client.get(path, params=params), 8)
                    if result.status_code not in TRANSIENT_STATUSES or last:
                        break
                except (asyncio.TimeoutError, httpx.RequestError):
                    if last:
                        raise
                await asyncio.sleep(RETRY_BACKOFF * 2**attempt)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        return None, "GitHub request timed out. Try again later."
    except httpx.RequestError:
        return None, "GitHub could not be reached. Try again later."
    if result.status_code == 429 or (
        result.status_code == 403 and
        (result.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in result.headers)
    ):
        return None, "GitHub rate limit reached. Try again later."
    if result.status_code != 200:
        return None, f"GitHub request failed (HTTP {result.status_code})."
    try:
        return result.json(), None
    except ValueError:
        return None, "GitHub returned an unreadable response."


def repository_fields(item):
    if not isinstance(item, dict) or item.get("private") is not False:
        return None
    name = item.get("full_name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name):
        return None
    if name.rsplit("/", 1)[1] in {".", ".."}:
        return None
    fields = ("language", "stargazers_count", "forks_count", "open_issues_count",
              "pushed_at", "archived", "fork")
    license_info = item.get("license")
    description = item.get("description")
    return {
        "repository": name,
        "url": f"https://github.com/{name}",
        "description": description[:400] if isinstance(description, str) else None,
        **{key: item.get(key) for key in fields},
        "license": license_info.get("spdx_id") if isinstance(license_info, dict) else None,
    }


def result_text(repositories=(), error=None):
    return json.dumps({"repositories": list(repositories), "error": error})


@tool
async def search_repositories(query: str) -> str:
    """Find up to five public GitHub repositories matching a GitHub repository search query."""
    query = query.strip()
    if not query or len(query) > 240:
        return result_text(error="Use a GitHub search query of 1 to 240 characters.")
    data, error = await github_get("/search/repositories", {"q": f"{query} is:public", "per_page": 5})
    if error:
        return result_text(error=error)
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return result_text(error="GitHub returned an unexpected search response.")
    return result_text(row for item in items[:5] if (row := repository_fields(item)))


@tool
async def get_repository_details(owner: str, repo: str) -> str:
    """Get public GitHub repository metadata for an exact owner and repository name."""
    if (not re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repo) or repo in {".", ".."}):
        return result_text(error="Provide a valid GitHub owner and repository name.")
    data, error = await github_get(f"/repos/{owner}/{repo}")
    if error:
        return result_text(error=error)
    row = repository_fields(data)
    return result_text([row]) if row else result_text(error="Public repository metadata unavailable.")
