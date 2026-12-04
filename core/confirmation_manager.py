"""Domain confirmation policy manager for Project JARVIS (VAJRA).

Decouples confirmation rules and token execution from the orchestrator and
brain so the application layer does not hardcode individual tool names.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable, Dict, List, Optional

from core.interfaces import ConfirmationDecision


@dataclass(frozen=True)
class ConfirmationRule:
    """Declarative policy rule for a confirmation-gated tool operation."""

    tool_name: str
    reason_builder: Callable[[Dict[str, Any]], Optional[str]]


def _telegram_reason(args: Dict[str, Any]) -> Optional[str]:
    message = str(args.get("text", "")).strip()
    reason = f"Send this Telegram message to the configured owner: {message}"
    attachment = str(args.get("file_path", "")).strip()
    if attachment:
        reason += f" Attach file: {attachment}"
    return reason


def _whatsapp_control_reason(args: Dict[str, Any]) -> Optional[str]:
    wa_action = str(args.get("action", "")).strip().lower()
    if wa_action in ("send", "send_message"):
        contact = str(args.get("contact", "")).strip()
        message = str(args.get("message", "")).strip()
        return f"Send WhatsApp message via whatsapp_control to '{contact}': {message}"
    return None


def _send_whatsapp_reason(args: Dict[str, Any]) -> Optional[str]:
    contact = str(args.get("contact", "")).strip()
    message = str(args.get("message", "")).strip()
    return f"Send this WhatsApp message to saved contact '{contact}': {message}"


def _write_file_reason(args: Dict[str, Any]) -> Optional[str]:
    if args.get("overwrite") is True:
        return f"Overwrite file '{args.get('file_path', '')}' with the requested content."
    return None


def _run_command_reason(args: Dict[str, Any]) -> Optional[str]:
    cmd = str(args.get("command", ""))
    if re.search(r"\b(?:del|erase|rm|rmdir|remove-item|format)\b", cmd, flags=re.IGNORECASE):
        return f"Run this potentially destructive command: {cmd}"
    return None


def _run_python_reason(args: Dict[str, Any]) -> Optional[str]:
    code = str(args.get("code", ""))
    if re.search(r"\.(?:remove|unlink|rmdir)\s*\(|\b(?:rmtree|remove|unlink)\s*\(", code, flags=re.IGNORECASE):
        return "Run Python code that may delete or remove files."
    return None


DEFAULT_CONFIRMATION_RULES: List[ConfirmationRule] = [
    ConfirmationRule("send_telegram", _telegram_reason),
    ConfirmationRule("whatsapp_control", _whatsapp_control_reason),
    ConfirmationRule("send_whatsapp", _send_whatsapp_reason),
    ConfirmationRule("write_file", _write_file_reason),
    ConfirmationRule("run_command", _run_command_reason),
    ConfirmationRule("run_python", _run_python_reason),
]


class ConfirmationManager:
    """Evaluates confirmation policies and resolves `CONFIRM <TOKEN>` commands."""

    _TOKEN_PATTERN = re.compile(r"CONFIRM\s+([A-F0-9]{16})", flags=re.IGNORECASE)

    def __init__(self, rules: Optional[List[ConfirmationRule]] = None) -> None:
        """Initialize with a list of declarative confirmation rules."""
        self._rules: Dict[str, List[ConfirmationRule]] = {}
        for rule in (rules if rules is not None else DEFAULT_CONFIRMATION_RULES):
            self._rules.setdefault(rule.tool_name, []).append(rule)

    def register_rule(self, rule: ConfirmationRule) -> None:
        """Register an additional confirmation rule."""
        self._rules.setdefault(rule.tool_name, []).append(rule)

    def evaluate(
        self,
        tool_name: str,
        args: Dict[str, Any],
        origin: str = "user",
    ) -> ConfirmationDecision:
        """Evaluate whether executing `tool_name` with `args` requires confirmation."""
        from core.prompt_security import enforce_tool_permission

        perm_decision = enforce_tool_permission(tool_name, args, origin=origin)
        if perm_decision.required:
            return perm_decision

        for rule in self._rules.get(tool_name, ()):
            reason = rule.reason_builder(args)
            if reason:
                return ConfirmationDecision(required=True, reason=reason)
        return ConfirmationDecision(required=False)

    def request_confirmation(
        self,
        tool_name: str,
        reason: str,
        callback: Callable[..., Any],
        args: Dict[str, Any],
    ) -> str:
        """Create a pending confirmation token via core.confirm and return its prompt."""
        from core.confirm import requires_confirmation

        return requires_confirmation(
            operation=tool_name,
            description=reason,
            callback=callback,
            name=tool_name,
            args=args,
        )

    def try_execute_token(self, user_input: str) -> Optional[str]:
        """If `user_input` matches `CONFIRM <16-hex>`, execute it and return the message."""
        match = self._TOKEN_PATTERN.fullmatch(user_input.strip())
        if not match:
            return None

        from core.confirm import execute_confirmation

        confirmation = execute_confirmation(match.group(1))
        result = confirmation.get("result")
        if confirmation.get("success") and getattr(result, "success", True):
            return str(getattr(result, "message", confirmation["message"]))
        return str(confirmation.get("message", "Confirmation could not be completed."))
