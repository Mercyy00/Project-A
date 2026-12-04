"""Model capability registry for Project JARVIS (VAJRA).

Provides a provider-agnostic capability abstraction describing tool calling,
vision, streaming, and context window limits per model.
"""

from __future__ import annotations

from typing import Dict, Optional
from pydantic import BaseModel, Field


class ModelCapabilities(BaseModel):
    """Capabilities and limits supported by a specific LLM model."""

    provider: str = Field(description="Provider identifier (gemini, openai, local)")
    model_name: str = Field(description="Canonical model name")
    supports_tool_calling: bool = Field(default=True)
    supports_vision: bool = Field(default=False)
    supports_streaming: bool = Field(default=True)
    context_window_tokens: int = Field(default=32768, ge=1024)
    max_output_tokens: int = Field(default=4096, ge=256)


_DEFAULT_CAPABILITIES: Dict[str, ModelCapabilities] = {
    "gemini-3.5-flash-lite": ModelCapabilities(
        provider="gemini",
        model_name="gemini-3.5-flash-lite",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=1_000_000,
        max_output_tokens=8192,
    ),
    "gemini-3.8-flash": ModelCapabilities(
        provider="gemini",
        model_name="gemini-3.8-flash",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=1_000_000,
        max_output_tokens=8192,
    ),
    "gemini-2.5-flash": ModelCapabilities(
        provider="gemini",
        model_name="gemini-2.5-flash",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=1_000_000,
        max_output_tokens=8192,
    ),
    "gemini-2.5-pro": ModelCapabilities(
        provider="gemini",
        model_name="gemini-2.5-pro",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=2_000_000,
        max_output_tokens=8192,
    ),
    "gpt-4o": ModelCapabilities(
        provider="openai",
        model_name="gpt-4o",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=128_000,
        max_output_tokens=16_384,
    ),
    "gpt-4o-mini": ModelCapabilities(
        provider="openai",
        model_name="gpt-4o-mini",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=128_000,
        max_output_tokens=16_384,
    ),
    "gpt-4.1": ModelCapabilities(
        provider="openai",
        model_name="gpt-4.1",
        supports_tool_calling=True,
        supports_vision=True,
        supports_streaming=True,
        context_window_tokens=1_000_000,
        max_output_tokens=32_768,
    ),
    "llama3.2": ModelCapabilities(
        provider="local",
        model_name="llama3.2",
        supports_tool_calling=True,
        supports_vision=False,
        supports_streaming=True,
        context_window_tokens=128_000,
        max_output_tokens=4096,
    ),
    "qwen2.5": ModelCapabilities(
        provider="local",
        model_name="qwen2.5",
        supports_tool_calling=True,
        supports_vision=False,
        supports_streaming=True,
        context_window_tokens=32_768,
        max_output_tokens=4096,
    ),
}


class ModelCapabilityRegistry:
    """Registry for querying and registering LLM model capabilities."""

    def __init__(self, initial: Optional[Dict[str, ModelCapabilities]] = None) -> None:
        self._models: Dict[str, ModelCapabilities] = dict(initial or _DEFAULT_CAPABILITIES)

    def register(self, capabilities: ModelCapabilities) -> None:
        """Register or override capabilities for a model."""
        self._models[capabilities.model_name.lower()] = capabilities

    def get(self, model_name: str, provider: Optional[str] = None) -> ModelCapabilities:
        """Return capabilities for a model, falling back to sensible provider defaults."""
        norm = (model_name or "").strip().lower()
        if norm in self._models:
            return self._models[norm]

        # Prefix match for versioned or local tags (e.g. "llama3.2:latest")
        base_tag = norm.split(":", 1)[0]
        if base_tag in self._models:
            return self._models[base_tag]

        inferred_provider = (provider or "").strip().lower()
        if not inferred_provider:
            if "gemini" in norm:
                inferred_provider = "gemini"
            elif norm.startswith(("gpt-", "o1", "o3", "o4")):
                inferred_provider = "openai"
            else:
                inferred_provider = "local"

        return ModelCapabilities(
            provider=inferred_provider,
            model_name=model_name,
            supports_tool_calling=inferred_provider in {"gemini", "openai"},
            supports_vision=inferred_provider in {"gemini", "openai"},
            supports_streaming=True,
            context_window_tokens=128_000 if inferred_provider != "local" else 32_768,
            max_output_tokens=4096,
        )

    def supports(self, model_name: str, capability: str, provider: Optional[str] = None) -> bool:
        """Check whether a model supports a named capability ('tool_calling', 'vision', 'streaming')."""
        caps = self.get(model_name, provider=provider)
        mapping = {
            "tool_calling": caps.supports_tool_calling,
            "tools": caps.supports_tool_calling,
            "vision": caps.supports_vision,
            "streaming": caps.supports_streaming,
        }
        return mapping.get(capability.lower(), False)


capability_registry = ModelCapabilityRegistry()
