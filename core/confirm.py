"""
Confirmation Safety Gate for JARVIS.

Ported from Mark LVI's core/confirm.py.
Enforces a non-forgeable safety gate for destructive system operations:
- Model cannot forge a confirmation parameter
- Dangerous operations issue a structured confirmation token
- Execution requires explicit user approval
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any, Callable, Dict, Optional

_pending_confirmations: Dict[str, Dict[str, Any]] = {}
_confirmations_lock = threading.Lock()
CONFIRMATION_TIMEOUT = 120.0  # seconds before token expires
MAX_TTL_SECONDS = 300.0  # hard pruning age for stale pending tokens


def _prune_expired_locked(now: Optional[float] = None) -> None:
    """Remove expired confirmation entries while holding _confirmations_lock."""
    current = now if now is not None else time.time()
    ttl = min(CONFIRMATION_TIMEOUT, MAX_TTL_SECONDS)
    expired_tokens = [
        tok
        for tok, item in _pending_confirmations.items()
        if current - float(item.get("created_at", 0.0)) > ttl
    ]
    for tok in expired_tokens:
        _pending_confirmations.pop(tok, None)


def requires_confirmation(operation: str, description: str, callback: Callable[..., Any], **kwargs) -> str:
    """Registers a high-risk operation and returns a confirmation prompt with a unique token."""
    token = secrets.token_hex(8).upper()
    now = time.time()
    with _confirmations_lock:
        _prune_expired_locked(now)
        _pending_confirmations[token] = {
            "operation": operation,
            "description": description,
            "callback": callback,
            "kwargs": kwargs,
            "created_at": now,
        }
    return (
        f"SAFETY GATE: Operation '{operation}' requires explicit confirmation.\n"
        f"Action: {description}\n"
        f"To confirm, reply with 'CONFIRM {token}' within {int(CONFIRMATION_TIMEOUT)} seconds."
    )


def execute_confirmation(token: str) -> Dict[str, Any]:
    """Validates confirmation token and executes the pending operation."""
    cleaned_token = token.strip().upper().replace("CONFIRM", "").strip()
    now = time.time()
    with _confirmations_lock:
        entry = _pending_confirmations.get(cleaned_token)
        if not entry:
            _prune_expired_locked(now)
            return {"success": False, "message": "Invalid or expired confirmation token."}

        if now - float(entry.get("created_at", 0.0)) > CONFIRMATION_TIMEOUT:
            _pending_confirmations.pop(cleaned_token, None)
            _prune_expired_locked(now)
            return {"success": False, "message": "Confirmation token has expired."}

        _pending_confirmations.pop(cleaned_token, None)
        _prune_expired_locked(now)

    try:
        cb = entry["callback"]
        result = cb(**entry["kwargs"])
        if getattr(result, "success", True) is False:
            return {
                "success": False,
                "message": getattr(result, "message", "The operation failed."),
                "result": result,
            }
        return {"success": True, "message": f"Operation '{entry['operation']}' executed successfully.", "result": result}
    except Exception as exc:
        return {"success": False, "message": f"Operation failed during execution: {str(exc)}"}


def cancel_confirmation(token: str) -> bool:
    """Cancels and removes a pending confirmation token if present.

    Args:
        token: Confirmation token string (with or without 'CONFIRM' prefix).

    Returns:
        bool: True if a matching pending token was found and removed, else False.
    """
    cleaned_token = token.strip().upper().replace("CONFIRM", "").strip()
    with _confirmations_lock:
        _prune_expired_locked()
        return _pending_confirmations.pop(cleaned_token, None) is not None
