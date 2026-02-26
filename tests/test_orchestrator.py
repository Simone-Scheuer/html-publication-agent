"""Tests for the orchestrator's tool dispatch and agent loop.

The OpenAI client and all MCP server functions are mocked so no real
network calls or file I/O happen during the test run.
"""
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers to build fake OpenAI-format response objects
# ---------------------------------------------------------------------------

def make_tool_call(call_id: str, name: str, inputs: dict) -> MagicMock:
    """Build a fake OpenAI ChatCompletionMessageToolCall."""
    tc = MagicMock()
    tc.id = call_id
    tc.function.name = name
    tc.function.arguments = json.dumps(inputs)
    return tc


def make_tool_response(tool_calls: list) -> MagicMock:
    """Build a fake response with finish_reason='tool_calls'."""
    response = MagicMock()
    response.choices[0].finish_reason = "tool_calls"
    response.choices[0].message.content = None
    response.choices[0].message.tool_calls = tool_calls
    return response


def make_stop_response(text: str = "Done!") -> MagicMock:
    """Build a fake response with finish_reason='stop'."""
    response = MagicMock()
    response.choices[0].finish_reason = "stop"
    response.choices[0].message.content = text
    response.choices[0].message.tool_calls = None
    return response


# ---------------------------------------------------------------------------
# dispatch_tool tests
# ---------------------------------------------------------------------------

class TestDispatchTool:
    def test_search_web_calls_web_search(self) -> None:
        with patch("agent.orchestrator.web_search") as mock_search:
            mock_search.return_value = [{"title": "t", "url": "u", "content": "c"}]
            from agent.orchestrator import dispatch_tool
            dispatch_tool("search_web", {"query": "Portland", "max_results": 3})
        mock_search.assert_called_once()
        assert mock_search.call_args[0][0] == "Portland"
        assert mock_search.call_args[1]["max_results"] == 3

    def test_search_web_defaults_max_results_to_5(self) -> None:
        with patch("agent.orchestrator.web_search") as mock_search:
            mock_search.return_value = []
            from agent.orchestrator import dispatch_tool
            dispatch_tool("search_web", {"query": "Portland"})
        assert mock_search.call_args[1]["max_results"] == 5

    def test_search_images_calls_search_images(self) -> None:
        with patch("agent.orchestrator.search_images") as mock_img:
            mock_img.return_value = [{"url": "u", "photographer": "p", "alt": "a"}]
            from agent.orchestrator import dispatch_tool
            dispatch_tool("search_images", {"query": "waterfront", "count": 4})
        mock_img.assert_called_once()
        assert mock_img.call_args[0][0] == "waterfront"
        assert mock_img.call_args[1]["count"] == 4

    def test_search_images_defaults_count_to_5(self) -> None:
        with patch("agent.orchestrator.search_images") as mock_img:
            mock_img.return_value = []
            from agent.orchestrator import dispatch_tool
            dispatch_tool("search_images", {"query": "mountains"})
        assert mock_img.call_args[1]["count"] == 5

    def test_read_html_calls_read_html_file(self) -> None:
        with patch("agent.orchestrator.read_html_file") as mock_read:
            mock_read.return_value = "<html>existing</html>"
            from agent.orchestrator import dispatch_tool
            result = dispatch_tool("read_html", {})
        mock_read.assert_called_once()
        assert "<html>existing</html>" in result

    def test_read_html_strips_base64_data_uris(self) -> None:
        """Base64 image data is stripped to avoid blowing up the LLM context."""
        html_with_base64 = (
            '<html><body>'
            '<img src="data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ==" alt="photo">'
            '</body></html>'
        )
        with patch("agent.orchestrator.read_html_file") as mock_read:
            mock_read.return_value = html_with_base64
            from agent.orchestrator import dispatch_tool
            result = dispatch_tool("read_html", {})
        assert "/9j/4AAQ" not in result
        assert "[embedded]" in result
        assert 'alt="photo"' in result

    def test_write_html_calls_write_html_file_without_embedding(self) -> None:
        """dispatch_tool for write_html saves raw HTML — no base64 embedding here."""
        with patch("agent.orchestrator.write_html_file") as mock_write, \
             patch("agent.orchestrator.embed_images_as_base64") as mock_embed:
            from agent.orchestrator import dispatch_tool
            result = dispatch_tool("write_html", {"content": "<html>new</html>"})
        mock_write.assert_called_once()
        assert mock_write.call_args[0][1] == "<html>new</html>"
        mock_embed.assert_not_called()  # embedding is deferred to run()
        assert "saved" in result.lower()

    def test_unknown_tool_returns_error_string(self) -> None:
        from agent.orchestrator import dispatch_tool
        result = dispatch_tool("nonexistent_tool", {}, Path("/tmp/output.html"))
        assert "unknown tool" in result.lower()


# ---------------------------------------------------------------------------
# output_path_for / slug tests
# ---------------------------------------------------------------------------

class TestOutputPathFor:
    def test_slug_strips_filler_words(self) -> None:
        from agent.orchestrator import _prompt_to_slug
        assert "brochure" not in _prompt_to_slug("Create an online brochure for Portland")
        assert "portland" in _prompt_to_slug("Create an online brochure for Portland")

    def test_slug_is_lowercase_kebab(self) -> None:
        from agent.orchestrator import _prompt_to_slug
        slug = _prompt_to_slug("San Francisco City Guide")
        assert slug == slug.lower()
        assert " " not in slug

    def test_slug_for_san_francisco(self) -> None:
        from agent.orchestrator import _prompt_to_slug
        assert "san-francisco" in _prompt_to_slug("Create a brochure for San Francisco")

    def test_output_path_for_returns_html_file(self, tmp_path: Path) -> None:
        from agent.orchestrator import output_path_for
        with patch("agent.orchestrator._OUTPUT_DIR", tmp_path):
            path = output_path_for("Create a guide for Paris")
        assert path.suffix == ".html"
        assert path.parent == tmp_path

    def test_output_path_for_increments_on_collision(self, tmp_path: Path) -> None:
        from agent.orchestrator import output_path_for
        with patch("agent.orchestrator._OUTPUT_DIR", tmp_path):
            first = output_path_for("Guide for Rome")
            first.touch()  # simulate first run having written the file
            second = output_path_for("Guide for Rome")
        assert first != second
        assert second.stem.endswith("-2")


# ---------------------------------------------------------------------------
# run() agent loop tests  (review=False isolates the draft phase)
# ---------------------------------------------------------------------------

ENV = {"OPENAI_API_KEY": "test", "PEXELS_API_KEY": "pexels-test", "TAVILY_API_KEY": "tavily-test"}


class TestRun:
    def _patched_run(self, responses: list):
        """Run the draft agent loop with a mocked OpenAI client (review disabled)."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = responses
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch.dict("os.environ", ENV, clear=False):
            from agent.orchestrator import run
            return run("Create a brochure for Portland", review=False), mock_client

    def test_returns_output_path_string(self) -> None:
        result, _ = self._patched_run([make_stop_response()])
        assert "output" in result.lower()
        assert result.endswith(".html")

    def test_terminates_on_stop(self) -> None:
        _, mock_client = self._patched_run([make_stop_response()])
        assert mock_client.chat.completions.create.call_count == 1

    def test_continues_loop_on_tool_calls(self) -> None:
        tool_response = make_tool_response([make_tool_call("c1", "read_html", {})])

        with patch("agent.orchestrator.read_html_file", return_value=""), \
             patch.dict("os.environ", ENV):
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = [
                tool_response, make_stop_response()
            ]
            with patch("agent.orchestrator.OpenAI", return_value=mock_client):
                from agent.orchestrator import run
                run("Make a page about Portland", review=False)

        assert mock_client.chat.completions.create.call_count == 2

    def test_tool_result_appended_as_tool_role_message(self) -> None:
        """After a tool call, the result should be a 'tool' role message (OpenAI format)."""
        tool_response = make_tool_response([make_tool_call("c42", "read_html", {})])

        with patch("agent.orchestrator.read_html_file", return_value="<html>old</html>"), \
             patch.dict("os.environ", ENV):
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = [
                tool_response, make_stop_response()
            ]
            with patch("agent.orchestrator.OpenAI", return_value=mock_client):
                from agent.orchestrator import run
                run("Update the Portland page", review=False)

        # call_args_list holds a reference to the live messages list, so by the
        # time we inspect it the loop has appended the final assistant stop message.
        # Layout: [system, user, assistant:tool_calls, tool:result, assistant:stop]
        # The second call's messages[-2] is the tool result.
        second_call_messages = mock_client.chat.completions.create.call_args_list[1][1]["messages"]
        tool_result_msg = second_call_messages[-2]
        assert tool_result_msg["role"] == "tool"
        assert tool_result_msg["tool_call_id"] == "c42"
        assert "<html>old</html>" in tool_result_msg["content"]

    def test_system_prompt_is_first_message(self) -> None:
        """System prompt must be role=system in messages[0], not a kwarg."""
        _, mock_client = self._patched_run([make_stop_response()])
        messages = mock_client.chat.completions.create.call_args[1]["messages"]
        assert messages[0]["role"] == "system"
        assert len(messages[0]["content"]) > 100


# ---------------------------------------------------------------------------
# Review loop tests
# ---------------------------------------------------------------------------

class TestReviewLoop:
    """Tests for the two-phase draft + review architecture."""

    def _make_write_html_response(self, html: str = "<!DOCTYPE html><html></html>") -> MagicMock:
        return make_tool_response([make_tool_call("w1", "write_html", {"content": html})])

    def test_review_disabled_makes_fewer_api_calls(self) -> None:
        """With review=False, only the draft phase runs."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [make_stop_response()]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=False)
        draft_calls = mock_client.chat.completions.create.call_count
        assert draft_calls == 1

    def test_review_enabled_makes_more_api_calls_than_draft_alone(self) -> None:
        """With review=True, review phase adds at least one more API call."""
        DRAFT_HTML = "<!DOCTYPE html><html><body>Draft</body></html>"
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            # Draft phase: write_html call then stop (loop breaks on write_html)
            self._make_write_html_response(DRAFT_HTML),
            # Review phase: stop immediately
            make_stop_response(),
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch("agent.orchestrator.write_html_file"), \
             patch("agent.orchestrator.embed_images_as_base64", return_value=DRAFT_HTML), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=True)
        assert mock_client.chat.completions.create.call_count == 2

    def test_review_system_prompt_is_review_prompt(self) -> None:
        """The review phase must use REVIEW_PROMPT, not SYSTEM_PROMPT."""
        from agent.prompts import REVIEW_PROMPT, SYSTEM_PROMPT
        DRAFT_HTML = "<!DOCTYPE html><html><body>Draft</body></html>"
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            self._make_write_html_response(DRAFT_HTML),
            make_stop_response(),
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch("agent.orchestrator.write_html_file"), \
             patch("agent.orchestrator.embed_images_as_base64", return_value=DRAFT_HTML), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=True)

        # Second call (review phase) should use REVIEW_PROMPT
        review_messages = mock_client.chat.completions.create.call_args_list[1][1]["messages"]
        assert review_messages[0]["role"] == "system"
        assert review_messages[0]["content"] == REVIEW_PROMPT
        assert review_messages[0]["content"] != SYSTEM_PROMPT

    def test_draft_html_is_included_in_review_user_message(self) -> None:
        """The draft HTML must appear in the review phase's user message."""
        DRAFT_HTML = "<!DOCTYPE html><html><body>My Draft</body></html>"
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            self._make_write_html_response(DRAFT_HTML),
            make_stop_response(),
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch("agent.orchestrator.write_html_file"), \
             patch("agent.orchestrator.embed_images_as_base64", return_value=DRAFT_HTML), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=True)

        review_messages = mock_client.chat.completions.create.call_args_list[1][1]["messages"]
        user_msg = next(m for m in review_messages if m["role"] == "user")
        assert "My Draft" in user_msg["content"]

    def test_review_html_replaces_draft_in_final_output(self) -> None:
        """If review phase writes HTML, that version is embedded and saved (not draft)."""
        DRAFT_HTML = "<!DOCTYPE html><html><body>Draft</body></html>"
        REVISED_HTML = "<!DOCTYPE html><html><body>Revised</body></html>"
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            self._make_write_html_response(DRAFT_HTML),
            self._make_write_html_response(REVISED_HTML),  # review phase writes a correction
        ]
        captured = {}
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch("agent.orchestrator.write_html_file") as mock_write_file, \
             patch("agent.orchestrator.embed_images_as_base64", side_effect=lambda h: h) as mock_embed, \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=True)

        # embed_images_as_base64 must be called with the REVISED HTML, not the draft
        mock_embed.assert_called_once_with(REVISED_HTML)

    def test_fallback_to_draft_if_review_produces_nothing(self) -> None:
        """If review phase fails to write HTML, the draft is used as final output."""
        DRAFT_HTML = "<!DOCTYPE html><html><body>Draft</body></html>"
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            self._make_write_html_response(DRAFT_HTML),
            make_stop_response("I reviewed it and it looks fine!"),  # no write_html
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch("agent.orchestrator.write_html_file"), \
             patch("agent.orchestrator.embed_images_as_base64", side_effect=lambda h: h) as mock_embed, \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Portland brochure", review=True)

        # Should fall back to embedding the draft
        mock_embed.assert_called_once_with(DRAFT_HTML)

    def test_refinement_prompt_includes_update_context(self, tmp_path: Path) -> None:
        """When out_path exists, user message should indicate it's an update."""
        existing_file = tmp_path / "existing.html"
        existing_file.write_text("<html><body>Original</body></html>")
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            make_stop_response(),
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("add more pictures", review=False, out_path=existing_file)

        messages = mock_client.chat.completions.create.call_args[1]["messages"]
        user_msg = messages[1]["content"]
        assert "UPDATING" in user_msg
        assert "read_html" in user_msg
        assert "add more pictures" in user_msg

    def test_new_publication_prompt_is_unchanged(self) -> None:
        """When no out_path is provided, user message is the raw prompt."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            make_stop_response(),
        ]
        with patch("agent.orchestrator.OpenAI", return_value=mock_client), \
             patch.dict("os.environ", ENV):
            from agent.orchestrator import run
            run("Create a brochure for Portland", review=False)

        messages = mock_client.chat.completions.create.call_args[1]["messages"]
        assert messages[1]["content"] == "Create a brochure for Portland"
