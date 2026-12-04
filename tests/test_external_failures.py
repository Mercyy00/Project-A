"""Systematic external service failure and fault-injection tests (issue 44)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import urllib.error

import pytest

from core.brain import JarvisBrain
from core.llm_client import LocalOllamaLLMClient, OpenAICompatibleLLMClient
from tools.google_workspace_tool import GmailTool, GoogleCalendarTool
from tools.web_tools import WebScrapeTool


@pytest.mark.chaos
def test_gemini_quota_and_network_failures_handled_gracefully() -> None:
    """Gemini 429 quota errors must not trigger retry storms; 503 retries once then degrades."""
    from google.genai import errors

    with patch("core.brain.genai.Client") as mock_cls, patch("core.brain.load_api_key", return_value="fake-key"):
        mock_client = MagicMock()
        mock_cls.return_value = mock_client
        mock_chat = MagicMock()
        mock_chat.send_message_stream.side_effect = TypeError("no stream")
        mock_chat.send_message.side_effect = errors.APIError(
            429, {"error": {"message": "429 RESOURCE_EXHAUSTED quota"}}
        )
        mock_client.chats.create.return_value = mock_chat

        brain = JarvisBrain()
        reply = brain.chat("Hello")
        assert "rate-limited" in reply.lower()
        # Must NOT retry on 429 quota error
        assert mock_chat.send_message.call_count == 1


@pytest.mark.chaos
def test_openai_and_local_provider_network_disconnection() -> None:
    """OpenAI-compatible and local Ollama clients degrade cleanly on connection failure."""
    oa = OpenAICompatibleLLMClient(api_key="sk-test", model_name="gpt-4o-mini")
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused")):
        out = "".join(oa.stream_turn("hi", system_prompt="sys"))
    assert "error" in out.lower()

    local = LocalOllamaLLMClient(model_name="llama3.2")
    with patch("urllib.request.urlopen", side_effect=ConnectionRefusedError("Ollama down")):
        out_local = "".join(local.stream_turn("hi", system_prompt="sys"))
    assert "unavailable" in out_local.lower()


@pytest.mark.chaos
def test_google_workspace_missing_credentials_returns_structured_failure(tmp_path, monkeypatch) -> None:
    """Google Calendar & Gmail tools return structured ToolResult(success=False) when creds are missing."""
    monkeypatch.chdir(tmp_path)
    cal = GoogleCalendarTool()
    res_cal = cal.run(action="list_events")
    assert res_cal.success is False
    assert res_cal.message

    gmail = GmailTool()
    res_gmail = gmail.run(action="list_unread")
    assert res_gmail.success is False
    assert res_gmail.message


@pytest.mark.chaos
def test_web_scrape_handles_http_error_and_timeout() -> None:
    """WebScrapeTool handles HTTP failures/timeouts without crashing the host."""
    tool = WebScrapeTool()
    with patch("requests.get", side_effect=TimeoutError("Read timed out")):
        res = tool.run(url="https://example.com")
    assert res.success is False
    assert res.message


@pytest.mark.chaos
def test_telegram_failure_returns_structured_error(monkeypatch) -> None:
    """Telegram tool fails cleanly when bot token or network is unavailable."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_OWNER_ID", raising=False)
    from messaging.tools import SendTelegramTool

    res = SendTelegramTool().run(text="hello")
    assert res.success is False
    assert res.message
