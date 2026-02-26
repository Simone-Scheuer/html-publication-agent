"""Tests for image_server business logic.

All Pexels API calls are mocked — no network access during test runs.
Tests target search_images() directly, isolating it from MCP wiring.
"""
import pytest
from unittest.mock import MagicMock, patch

from mcp_servers.image_server.server import search_images


FAKE_API_KEY = "test-key-abc"

# Minimal Pexels API response fixture
PEXELS_RESPONSE = {
    "photos": [
        {
            "id": 1,
            "alt": "A beautiful mountain",
            "photographer": "Jane Doe",
            "src": {
                "large2x": "https://images.pexels.com/photos/1/large2x.jpg",
                "large": "https://images.pexels.com/photos/1/large.jpg",
            },
        },
        {
            "id": 2,
            "alt": "Forest at dawn",
            "photographer": "John Smith",
            "src": {
                "large2x": "https://images.pexels.com/photos/2/large2x.jpg",
                "large": "https://images.pexels.com/photos/2/large.jpg",
            },
        },
        {
            "id": 3,
            "alt": "Desert dunes",
            "photographer": "Alice Lee",
            "src": {
                "large2x": "https://images.pexels.com/photos/3/large2x.jpg",
                "large": "https://images.pexels.com/photos/3/large.jpg",
            },
        },
    ],
    "total_results": 3,
}


def make_mock_response(data: dict, status_code: int = 200) -> MagicMock:
    mock = MagicMock()
    mock.status_code = status_code
    mock.json.return_value = data
    mock.raise_for_status = MagicMock()
    return mock


class TestSearchImages:
    def test_returns_list_of_dicts(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=3)
        assert isinstance(results, list)
        assert all(isinstance(r, dict) for r in results)

    def test_returns_requested_count(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=3)
        assert len(results) == 3

    def test_result_contains_required_fields(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=1)
        assert "url" in results[0]
        assert "photographer" in results[0]
        assert "alt" in results[0]

    def test_url_uses_large2x_src(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=1)
        assert results[0]["url"] == "https://images.pexels.com/photos/1/large2x.jpg"

    def test_photographer_and_alt_are_mapped_correctly(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=1)
        assert results[0]["photographer"] == "Jane Doe"
        assert results[0]["alt"] == "A beautiful mountain"

    def test_sends_authorization_header(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            search_images("mountains", FAKE_API_KEY, count=3)
        _, kwargs = mock_get.call_args
        assert kwargs["headers"]["Authorization"] == FAKE_API_KEY

    def test_passes_query_as_param(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            search_images("mountain lakes", FAKE_API_KEY, count=3)
        _, kwargs = mock_get.call_args
        assert kwargs["params"]["query"] == "mountain lakes"

    def test_returns_empty_list_on_http_error(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.side_effect = Exception("network error")
            results = search_images("mountains", FAKE_API_KEY, count=3)
        assert results == []

    def test_returns_empty_list_when_api_returns_no_photos(self) -> None:
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response({"photos": [], "total_results": 0})
            results = search_images("xyznonexistent", FAKE_API_KEY, count=5)
        assert results == []

    def test_count_capped_by_available_results(self) -> None:
        """Requesting more images than available should return only what exists."""
        with patch("mcp_servers.image_server.server.requests.get") as mock_get:
            mock_get.return_value = make_mock_response(PEXELS_RESPONSE)
            results = search_images("mountains", FAKE_API_KEY, count=10)
        assert len(results) == 3  # only 3 in fixture
