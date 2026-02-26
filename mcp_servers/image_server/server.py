"""Image Search MCP Server.

Wraps the Pexels API to provide contextually relevant images for HTML publications.
Exposes a single MCP tool: search_images(query, count).

Pexels API docs: https://www.pexels.com/api/documentation/
API key expected in environment variable: PEXELS_API_KEY
"""
import os
import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

PEXELS_SEARCH_URL = "https://api.pexels.com/v1/search"


# ---------------------------------------------------------------------------
# Pure business logic — import these in tests
# ---------------------------------------------------------------------------

def search_images(query: str, api_key: str, count: int = 5) -> list[dict]:
    """Search Pexels for images matching query.

    Args:
        query:   Search term (e.g. "Portland skyline", "artisan coffee").
        api_key: Pexels API key.
        count:   Maximum number of images to return (default 5).

    Returns:
        List of dicts with keys: url (large2x), photographer, alt.
        Returns empty list on any API or network error.
    """
    try:
        response = requests.get(
            PEXELS_SEARCH_URL,
            headers={"Authorization": api_key},
            params={"query": query, "per_page": count},
            timeout=10,
        )
        response.raise_for_status()
        photos = response.json().get("photos", [])
        return [
            {
                "url": photo["src"]["large2x"],
                "photographer": photo["photographer"],
                "alt": photo.get("alt", query),
            }
            for photo in photos
        ]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# MCP Server — thin wrapper around the pure function above
# ---------------------------------------------------------------------------

mcp = FastMCP("image-search")


@mcp.tool()
def search_images_tool(query: str, count: int = 5) -> list[dict]:
    """Search for images on Pexels relevant to the given query.

    Args:
        query: Descriptive search term for the images needed (e.g. "Portland waterfront").
        count: Number of images to return (default 5, max 15).

    Returns a list of image objects with url, photographer, and alt fields.
    """
    api_key = os.environ.get("PEXELS_API_KEY", "")
    return search_images(query, api_key, count=min(count, 15))


if __name__ == "__main__":
    mcp.run()
