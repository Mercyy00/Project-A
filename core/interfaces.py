"""Layer boundary interfaces for Project JARVIS (VAJRA) core.

Defines abstract Protocol contracts separating:
- Application Layer: OrchestratorPort
- Domain Services: ContextManagerPort, ConfirmationPolicyPort, ToolExecutorPort
- Infrastructure Adapters: LLMClientPort
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Generator, List, Optional, Protocol, runtime_checkable


@dataclass(frozen=True)
class ConfirmationDecision:
    """Result of evaluating whether a tool call requires user confirmation."""

    required: bool
    reason: Optional[str] = None
    prompt: Optional[str] = None


@runtime_checkable
class LLMClientPort(Protocol):
    """Infrastructure port for interacting with a language model provider."""

    model_name: str
    chat_session: Any

    def init_session(self, system_prompt: str, history: List[Dict[str, str]]) -> None:
        """Initialize or reset the underlying model chat session."""

    def send_attachments(
        self,
        instruction_prompt: str,
        paths: List[str],
        system_prompt: str,
        history: List[Dict[str, str]],
    ) -> str:
        """Send a multimodal prompt with file attachments and return text."""

    def stream_turn(
        self,
        user_message: str,
        system_prompt: str,
        tools: Optional[List[Callable[..., Any]]] = None,
        cancel_event: Optional[Any] = None,
    ) -> Generator[str, None, None]:
        """Stream response chunks for a single user turn."""


@runtime_checkable
class ContextManagerPort(Protocol):
    """Domain port for conversation history, memory hydration, and prompt assembly."""

    history: List[Dict[str, str]]
    max_history_entries: int
    system_prompt: str

    def load_memory_history(self) -> None:
        """Hydrate recent conversation history from persistent memory."""

    def get_effective_system_prompt(self) -> str:
        """Build the effective system prompt with adaptive user/desktop context."""

    def append_turn(self, user_content: str, model_content: str) -> None:
        """Append a user/model turn pair and compact history if needed."""

    def compact_history(self, keep_last: Optional[int] = None) -> None:
        """Trim history to bounded capacity."""

    def reset(self) -> None:
        """Clear conversation history."""

    def get_history(self) -> List[Dict[str, str]]:
        """Return a shallow copy of conversation history."""


@runtime_checkable
class ConfirmationPolicyPort(Protocol):
    """Domain port for evaluating and executing confirmation-gated actions."""

    def evaluate(self, tool_name: str, args: Dict[str, Any]) -> ConfirmationDecision:
        """Determine whether a tool invocation requires explicit user confirmation."""

    def request_confirmation(
        self,
        tool_name: str,
        reason: str,
        callback: Callable[..., Any],
        args: Dict[str, Any],
    ) -> str:
        """Register a pending confirmation token and return the user prompt."""

    def try_execute_token(self, user_input: str) -> Optional[str]:
        """If user_input is a valid `CONFIRM <TOKEN>` command, execute and return result text."""


@runtime_checkable
class ToolExecutorPort(Protocol):
    """Domain/application port for tool discovery, selection, and execution."""

    last_tool_steps: List[str]
    tools: List[Callable[..., Any]]

    def discover_tools(self) -> List[Callable[..., Any]]:
        """Discover and return callable tool wrappers."""

    def select_tools_for_request(self, user_message: str) -> List[Callable[..., Any]]:
        """Select the subset of tools relevant to a user request."""

    def execute_registered_tool(self, name: str, args: Optional[Dict[str, Any]] = None) -> Any:
        """Execute a registered tool, enforcing confirmation policies."""


@runtime_checkable
class OrchestratorPort(Protocol):
    """Application layer port for handling conversation turns and streaming."""

    def chat(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> str:
        """Process a user message synchronously and return the full reply."""

    def chat_stream(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> Generator[str, None, None]:
        """Process a user message and stream response chunks."""

    def process_input(self, text: str) -> str:
        """Unified single-string entrypoint."""

    def interrupt(self) -> None:
        """Interrupt active generation."""

    def abort(self) -> None:
        """Abort active generation."""
