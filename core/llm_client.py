"""Infrastructure adapter for Google Gemini LLM interactions.

Implements `LLMClientPort` using `google-genai`, isolating SDK specifics,
session initialization, model deprecation fallback, and retry/backoff logic
from the application orchestrator.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Generator, List, Optional

from google import genai
from google.genai import errors, types

from core.model_capabilities import ModelCapabilities, capability_registry

logger = logging.getLogger(__name__)


class GeminiLLMClient:
    """Google Gemini implementation of `LLMClientPort`."""

    provider_name: str = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str,
        client_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        """Initialize the Gemini SDK client."""
        factory = client_factory or genai.Client
        self.client: Optional[Any] = factory(api_key=api_key)
        self.model_name: str = model_name
        self.chat_session: Optional[Any] = None

    @property
    def capabilities(self) -> ModelCapabilities:
        """Return capability metadata for the active Gemini model."""
        return capability_registry.get(self.model_name, provider="gemini")

    def init_session(self, system_prompt: str, history: List[Dict[str, str]]) -> None:
        """Initialize or reset the Gemini multi-turn chat session."""
        if self.client is None:
            self.chat_session = None
            return

        config = types.GenerateContentConfig(system_instruction=system_prompt)
        session_history = [
            {
                "role": entry["role"],
                "parts": [{"text": entry.get("content", "")}],
            }
            for entry in history
            if entry.get("role") in {"user", "model"} and entry.get("content")
        ]
        try:
            create_kwargs: Dict[str, Any] = {
                "model": self.model_name,
                "config": config,
            }
            if session_history:
                create_kwargs["history"] = session_history
            self.chat_session = self.client.chats.create(**create_kwargs)
        except errors.APIError as err:
            err_str = str(err).lower()
            if self.model_name == "gemini-2.5-flash" and ("no longer available" in err_str or "not found" in err_str):
                self.model_name = "gemini-3.8-flash"
                fallback_history: Any = session_history
                if self.chat_session is not None and hasattr(self.chat_session, "get_history"):
                    try:
                        fallback_history = self.chat_session.get_history()
                    except Exception:
                        pass
                fallback_kwargs: Dict[str, Any] = {
                    "model": self.model_name,
                    "config": config,
                }
                if fallback_history:
                    fallback_kwargs["history"] = fallback_history
                self.chat_session = self.client.chats.create(**fallback_kwargs)
            else:
                raise

    def send_attachments(
        self,
        instruction_prompt: str,
        paths: List[str],
        system_prompt: str,
        history: List[Dict[str, str]],
    ) -> str:
        """Send a multimodal prompt with local file attachments to Gemini."""
        from core.attachments import build_parts

        if self.chat_session is None:
            self.init_session(system_prompt, history)
        if self.chat_session is None:
            return "Gemini chat session is currently unavailable."

        parts = build_parts(instruction_prompt, paths)
        response = self.chat_session.send_message(parts)
        return (response.text or "").strip()

    def stream_turn(
        self,
        user_message: str,
        system_prompt: str,
        tools: Optional[List[Callable[..., Any]]] = None,
        cancel_event: Optional[Any] = None,
        history_getter: Optional[Callable[[], List[Dict[str, str]]]] = None,
    ) -> Generator[str, None, None]:
        """Stream response text from Gemini, retrying once on transient 503 outage."""
        backoff_delays = [0.5]
        cleaned_input = user_message.strip()
        request_config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=tools or None,
        )

        for attempt in range(len(backoff_delays) + 1):
            if cancel_event and cancel_event.is_set():
                return
            try:
                chunks: List[str] = []
                if hasattr(self.chat_session, "send_message_stream"):
                    try:
                        response_stream = self.chat_session.send_message_stream(
                            cleaned_input, config=request_config
                        )
                        for chunk in response_stream:
                            if cancel_event and cancel_event.is_set():
                                return
                            chunk_text = ""
                            if hasattr(chunk, "candidates") and chunk.candidates:
                                for cand in chunk.candidates:
                                    if getattr(cand, "content", None) is None or not getattr(cand.content, "parts", None):
                                        continue
                                    for part in cand.content.parts:
                                        if getattr(part, "thought", False) is True:
                                            continue
                                        if hasattr(part, "text") and part.text:
                                            chunk_text += part.text
                            elif hasattr(chunk, "text") and chunk.text:
                                chunk_text = chunk.text
                            if chunk_text:
                                chunks.append(chunk_text)
                                yield chunk_text
                    except (TypeError, AttributeError):
                        chunks = []

                if cancel_event and cancel_event.is_set():
                    return

                if chunks:
                    return

                if cancel_event and cancel_event.is_set():
                    return
                response = self.chat_session.send_message(cleaned_input, config=request_config)
                if cancel_event and cancel_event.is_set():
                    return
                response_text = response.text.strip() if hasattr(response, "text") and response.text else ""
                if response_text:
                    yield response_text
                return

            except errors.APIError as err:
                if cancel_event and cancel_event.is_set():
                    return
                err_str = str(err).lower()
                if self.model_name == "gemini-2.5-flash" and ("no longer available" in err_str or "not found" in err_str):
                    self.model_name = "gemini-3.8-flash"
                    self.init_session(system_prompt, history_getter() if history_getter else [])
                    continue

                if any(k in err_str for k in ("quota", "rate limit", "429", "resource_exhausted")):
                    logger.warning("Gemini quota limit reached: %s", err.message)
                    yield "Gemini is rate-limited right now. Please wait before trying again."
                    return

                if any(k in err_str for k in ("503", "high demand", "unavailable")):
                    if attempt < len(backoff_delays):
                        delay = backoff_delays[attempt]
                        if cancel_event and (
                            isinstance(cancel_event, asyncio.Event)
                            or inspect.iscoroutinefunction(getattr(cancel_event, "wait", None))
                        ):
                            deadline = time.monotonic() + delay
                            while not cancel_event.is_set() and time.monotonic() < deadline:
                                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
                        elif cancel_event and hasattr(cancel_event, "wait"):
                            cancel_event.wait(timeout=delay)
                        else:
                            time.sleep(delay)
                        continue

                print(f"[!] Gemini API error occurred: {err.message}", file=sys.stderr)
                yield "I encountered an error communicating with my neural core."
                return

            except Exception as err:
                if cancel_event and cancel_event.is_set():
                    return
                print(f"[!] Unexpected error during Gemini streaming: {err}", file=sys.stderr)
                yield "I encountered an internal error processing your request."
                return


class OpenAICompatibleLLMClient:
    """OpenAI-compatible REST adapter implementing `LLMClientPort`.

    Supports OpenAI, Groq, Together, LM Studio, vLLM, or any `/v1/chat/completions`
    endpoint configured via `OPENAI_BASE_URL` and `OPENAI_API_KEY`.
    """

    provider_name: str = "openai"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        self.api_key: str = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
        self.model_name: str = model_name or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
        self.base_url: str = (
            base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        self.client: Optional[Any] = None
        self.chat_session: Optional[Any] = None
        self._history: List[Dict[str, str]] = []

    @property
    def capabilities(self) -> ModelCapabilities:
        """Return capability metadata for the active OpenAI-compatible model."""
        return capability_registry.get(self.model_name, provider="openai")

    def init_session(self, system_prompt: str, history: List[Dict[str, str]]) -> None:
        """Store normalized conversation history for stateless REST completions."""
        self._history = list(history)

    def send_attachments(
        self,
        instruction_prompt: str,
        paths: List[str],
        system_prompt: str,
        history: List[Dict[str, str]],
    ) -> str:
        """Handle attachment requests if vision is supported, else fail clearly."""
        if not self.capabilities.supports_vision:
            return f"Model '{self.model_name}' does not support vision/attachments."
        return "".join(self.stream_turn(instruction_prompt, system_prompt=system_prompt))

    def stream_turn(
        self,
        user_message: str,
        system_prompt: str,
        tools: Optional[List[Callable[..., Any]]] = None,
        cancel_event: Optional[Any] = None,
        history_getter: Optional[Callable[[], List[Dict[str, str]]]] = None,
    ) -> Generator[str, None, None]:
        """Call `/chat/completions` and yield the assistant reply."""
        if cancel_event and cancel_event.is_set():
            return
        if not self.api_key:
            yield "OPENAI_API_KEY is not configured for the OpenAI-compatible provider."
            return

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        hist = history_getter() if history_getter else self._history
        for entry in hist:
            role = "assistant" if entry.get("role") == "model" else entry.get("role", "user")
            content = entry.get("content", "")
            if content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_message.strip()})

        payload = json.dumps({
            "model": self.model_name,
            "messages": messages,
            "stream": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:  # nosec B310
                data = json.loads(resp.read().decode("utf-8"))
            text = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
            if text:
                yield text
        except urllib.error.HTTPError as err:
            logger.warning("OpenAI-compatible HTTP error %s: %s", err.code, err.reason)
            yield f"Provider HTTP error ({err.code})."
        except Exception as err:
            logger.warning("OpenAI-compatible request failed: %s", err)
            yield "I encountered an error communicating with the OpenAI-compatible provider."


class LocalOllamaLLMClient:
    """Local Ollama REST adapter implementing `LLMClientPort`."""

    provider_name: str = "local"

    def __init__(
        self,
        model_name: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        self.model_name: str = model_name or os.getenv("OLLAMA_MODEL") or "llama3.2"
        self.base_url: str = (
            base_url or os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"
        ).rstrip("/")
        self.client: Optional[Any] = None
        self.chat_session: Optional[Any] = None
        self._history: List[Dict[str, str]] = []

    @property
    def capabilities(self) -> ModelCapabilities:
        """Return capability metadata for the local Ollama model."""
        return capability_registry.get(self.model_name, provider="local")

    def init_session(self, system_prompt: str, history: List[Dict[str, str]]) -> None:
        """Store normalized conversation history for local Ollama calls."""
        self._history = list(history)

    def send_attachments(
        self,
        instruction_prompt: str,
        paths: List[str],
        system_prompt: str,
        history: List[Dict[str, str]],
    ) -> str:
        if not self.capabilities.supports_vision:
            return f"Local model '{self.model_name}' does not support vision/attachments."
        return "".join(self.stream_turn(instruction_prompt, system_prompt=system_prompt))

    def stream_turn(
        self,
        user_message: str,
        system_prompt: str,
        tools: Optional[List[Callable[..., Any]]] = None,
        cancel_event: Optional[Any] = None,
        history_getter: Optional[Callable[[], List[Dict[str, str]]]] = None,
    ) -> Generator[str, None, None]:
        """Call local Ollama `/api/chat` endpoint and yield assistant response."""
        if cancel_event and cancel_event.is_set():
            return
        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        hist = history_getter() if history_getter else self._history
        for entry in hist:
            role = "assistant" if entry.get("role") == "model" else entry.get("role", "user")
            content = entry.get("content", "")
            if content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_message.strip()})

        payload = json.dumps({
            "model": self.model_name,
            "messages": messages,
            "stream": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:  # nosec B310
                data = json.loads(resp.read().decode("utf-8"))
            text = data.get("message", {}).get("content", "").strip()
            if text:
                yield text
        except Exception as err:
            logger.warning("Local Ollama request failed: %s", err)
            yield "Local LLM service is unavailable. Ensure Ollama is running."


def create_llm_client(
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
    api_key: Optional[str] = None,
    client_factory: Optional[Callable[..., Any]] = None,
) -> Any:
    """Factory that instantiates the configured LLM provider adapter."""
    selected = (provider or os.getenv("LLM_PROVIDER") or "gemini").strip().lower()
    if selected in ("openai", "openai_compatible"):
        return OpenAICompatibleLLMClient(api_key=api_key, model_name=model_name)
    if selected in ("local", "ollama"):
        return LocalOllamaLLMClient(model_name=model_name)
    resolved_model = (
        model_name or os.getenv("GEMINI_MODEL") or os.getenv("MODEL_NAME") or "gemini-3.5-flash-lite"
    )
    return GeminiLLMClient(
        api_key=api_key or "",
        model_name=resolved_model,
        client_factory=client_factory,
    )

