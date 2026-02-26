"""Tests for search_server business logic.

All Tavily API calls are mocked — no network access during test runs.
Tests target web_search() directly, isolating it from MCP wiring.
"""
import pytest
from unittest.mock import MagicMock, patch

from mcp_servers.search_server.server import web_search

FAKE_API_KEY = "tvly-test-key"

TAVILY_RESPONSE = {
    "results": [
        {
            "title": "Portland Tourism Guide",
            "url": "https://example.com/portland",
            "content": "Portland is known for its food scene and outdoor activities.",
            "score": 0.95,
        },
        {
            "title": "Best Restaurants in Portland",
            "url": "https://example.com/restaurants",
            "content": "Top dining spots include Tasty n Daughters and Le Pigeon.",
            "score": 0.88,
        },
        {
            "title": "Portland Attractions",
            "url": "https://example.com/attractions",
            "content": "Visit Powell's Books, the Japanese Garden, and Mount Hood.",
            "score": 0.82,
        },
    ]
}


def make_mock_client(response: dict) -> MagicMock:
    client = MagicMock()
    client.search.return_value = response
    return client


class TestWebSearch:
    def test_returns_list_of_dicts(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(TAVILY_RESPONSE)
            results = web_search("Portland tourism", FAKE_API_KEY, max_results=3)
        assert isinstance(results, list)
        assert all(isinstance(r, dict) for r in results)

    def test_returns_correct_number_of_results(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(TAVILY_RESPONSE)
            results = web_search("Portland tourism", FAKE_API_KEY, max_results=3)
        assert len(results) == 3

    def test_result_contains_required_fields(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(TAVILY_RESPONSE)
            results = web_search("Portland tourism", FAKE_API_KEY, max_results=1)
        assert "title" in results[0]
        assert "url" in results[0]
        assert "content" in results[0]

    def test_maps_fields_correctly(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(TAVILY_RESPONSE)
            results = web_search("Portland tourism", FAKE_API_KEY, max_results=1)
        assert results[0]["title"] == "Portland Tourism Guide"
        assert results[0]["url"] == "https://example.com/portland"
        assert "food scene" in results[0]["content"]

    def test_passes_api_key_to_client(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(TAVILY_RESPONSE)
            web_search("Portland", FAKE_API_KEY, max_results=3)
        MockClient.assert_called_once_with(api_key=FAKE_API_KEY)

    def test_passes_query_and_max_results_to_search(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            mock_client = make_mock_client(TAVILY_RESPONSE)
            MockClient.return_value = mock_client
            web_search("best coffee shops", FAKE_API_KEY, max_results=5)
        mock_client.search.assert_called_once_with("best coffee shops", max_results=5)

    def test_returns_empty_list_on_exception(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.side_effect = Exception("auth error")
            results = web_search("Portland", FAKE_API_KEY, max_results=3)
        assert results == []

    def test_returns_empty_list_when_no_results(self) -> None:
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client({"results": []})
            results = web_search("xyznonexistent", FAKE_API_KEY, max_results=5)
        assert results == []

    def test_handles_missing_optional_fields_gracefully(self) -> None:
        """Results with missing title/url/content should return empty strings, not crash."""
        sparse_response = {"results": [{"score": 0.5}]}
        with patch("mcp_servers.search_server.server.TavilyClient") as MockClient:
            MockClient.return_value = make_mock_client(sparse_response)
            results = web_search("something", FAKE_API_KEY, max_results=1)
        assert results[0]["title"] == ""
        assert results[0]["url"] == ""
        assert results[0]["content"] == ""
