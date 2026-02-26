"""HTML Writer MCP Server.

Provides two MCP tools for managing the single output HTML publication file:
- read_html: returns the current file content (empty string if not yet created)
- write_html: writes or overwrites the file, creating parent directories as needed

The output path defaults to output/output.html relative to the project root.
Tests import read_html_file / write_html_file directly to avoid MCP overhead.
"""
import asyncio
import base64
import re
from pathlib import Path

import requests
from mcp.server.fastmcp import FastMCP

OUTPUT_PATH = Path(__file__).parent.parent.parent / "output" / "output.html"


# ---------------------------------------------------------------------------
# Pure business logic — import these in tests
# ---------------------------------------------------------------------------

def embed_images_as_base64(html: str) -> str:
    """Replace external image URLs with base64 data URIs.

    Handles both HTML src attributes (<img src="https://...">) and CSS
    background-image references (url('https://...') or url("https://...")).
    Images that cannot be fetched are left with their original URL unchanged.
    """
    def _fetch_data_uri(url: str) -> str | None:
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
            b64 = base64.b64encode(resp.content).decode("ascii")
            return f"data:{content_type};base64,{b64}"
        except Exception:
            return None

    def _replace_src(match: re.Match) -> str:
        data_uri = _fetch_data_uri(match.group(1))
        return f'src="{data_uri}"' if data_uri else match.group(0)

    def _replace_css_url(match: re.Match) -> str:
        quote, url = match.group(1), match.group(2)
        data_uri = _fetch_data_uri(url)
        # Only embed actual images — leave font/CSS @import urls unchanged
        if data_uri and data_uri.startswith("data:image/"):
            return f"url({quote}{data_uri}{quote})"
        return match.group(0)

    html = re.sub(r'src="(https?://[^"]+)"', _replace_src, html)
    html = re.sub(r"url\((['\"])(https?://[^'\"]+)\1\)", _replace_css_url, html)
    return html


def read_html_file(path: Path) -> str:
    """Read HTML file at path. Returns empty string if the file does not exist."""
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def write_html_file(path: Path, content: str) -> str:
    """Write content to HTML file at path, creating parent directories as needed.

    Returns the resolved absolute path of the written file as a string.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return str(path.resolve())


# ---------------------------------------------------------------------------
# MCP Server — thin wrappers around the pure functions above
# ---------------------------------------------------------------------------

mcp = FastMCP("html-writer")


@mcp.tool()
def read_html() -> str:
    """Read the current output HTML publication file.

    Returns the full HTML content, or a notice string if the file does not exist yet.
    """
    content = read_html_file(OUTPUT_PATH)
    return content if content else "(output file does not exist yet)"


@mcp.tool()
def write_html(content: str) -> str:
    """Write or overwrite the output HTML publication file with the provided HTML content.

    Args:
        content: Complete HTML document to write to the output file.

    Returns a confirmation message with the resolved file path.
    """
    path = write_html_file(OUTPUT_PATH, content)
    return f"Successfully written to {path}"


if __name__ == "__main__":
    mcp.run()
