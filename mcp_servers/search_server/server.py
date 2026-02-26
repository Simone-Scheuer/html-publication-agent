"""Web Search MCP Server.

Wraps the Tavily API to provide factual research for HTML publications.
The agent calls this server to gather content (descriptions, facts, context)
before generating HTML, resulting in more accurate and detailed output.

Exposes a single MCP tool: web_search(query, max_results).

Tavily docs: https://docs.tavily.com
API key expected in environment variable: TAVILY_API_KEY
"""
import os
from dotenv import load_dotenv
from tavily import TavilyClient
from mcp.server.fastmcp import FastMCP

load_dotenv()


# ---------------------------------------------------------------------------
# Pure business logic — import these in tests
# ---------------------------------------------------------------------------

def web_search(query: str, api_key: str, max_results: int = 5) -> list[dict]:
    """Search the web via Tavily for content relevant to query.

    Args:
        query:       Search term (e.g. "Portland tourist attractions 2024").
        api_key:     Tavily API key.
        max_results: Maximum number of results to return (default 5).

    Returns:
        List of dicts with keys: title, url, content.
        Returns empty list on any API or network error.
    """
    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(query, max_results=max_results)
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "content": r.get("content", ""),
            }
            for r in response.get("results", [])
        ]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# MCP Server — thin wrapper around the pure function above
# ---------------------------------------------------------------------------

mcp = FastMCP("web-search")


@mcp.tool()
def search_web(query: str, max_results: int = 5) -> list[dict]:
    """Search the web for factual content to populate an HTML publication.

    Args:
        query:       Research query (e.g. "top restaurants Portland Oregon").
        max_results: Number of results to return (default 5, max 10).

    Returns a list of results with title, url, and content snippet fields.
    """
    api_key = os.environ.get("TAVILY_API_KEY", "")
    return web_search(query, api_key, max_results=min(max_results, 10))


if __name__ == "__main__":
    mcp.run()
