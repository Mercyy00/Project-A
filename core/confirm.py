"""Confirmation Safety Gate for Project JARVIS (VAJRA).

Enforces a non-forgeable safety gate for destructive or privileged operations:
- Binds every token to exact operation, canonical arguments digest, user session,
  and explicit expiry timestamp.
- Enforces one-time use and replay prevention via consumed-token tracking.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any, Callable, Dict, Optional, Set

_pending_confirmations: Dict[str, Dict[str, Any]] = {}
_consumed_tokens: Set[str] = set()
_confirmations_lock = threading.Lock()
CONFIRMATION_TIMEOUT = 120.0  # seconds before token expires
MAX_TTL_SECONDS = 300.0  # hard pruning age for stale pending tokens


def _compute_action_digest(operation: str, kwargs: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 digest binding operation and arguments."""
    canonical = json.dumps({"operation": operation, "kwargs": kwargs}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _prune_expired_locked(now: Optional[float] = None) -> None:
    """Remove expired confirmation entries while holding _confirmations_lock."""
    current = now if now is not None else time.time()
    expired_tokens = [
        tok
        for tok, item in _pending_confirmations.items()
        if current > float(item.get("expires_at", 0.0))
        or current - float(item.get("created_at", 0.0)) > MAX_TTL_SECONDS
    ]
    for tok in expired_tokens:
        _pending_confirmations.pop(tok, None)


def requires_confirmation(
    operation: str,
    description: str,
    callback: Callable[..., Any],
    session_id: str = "default",
    ttl_seconds: Optional[float] = None,
    **kwargs: Any,
) -> str:
    """Register a high-risk operation and return a bound confirmation prompt."""
    token = secrets.token_hex(8).upper()
    now = time.time()
    effective_ttl = min(float(ttl_seconds or CONFIRMATION_TIMEOUT), MAX_TTL_SECONDS)
    action_digest = _compute_action_digest(operation, kwargs)

    with _confirmations_lock:
        _prune_expired_locked(now)
        _pending_confirmations[token] = {
            "operation": operation,
            "description": description,
            "callback": callback,
            "kwargs": kwargs,
            "session_id": session_id,
            "action_digest": action_digest,
            "created_at": now,
            "expires_at": now + effective_ttl,
            "consumed": False,
        }
    return (
        f"SAFETY GATE: Operation '{operation}' requires explicit confirmation.\n"
        f"Action: {description}\n"
        f"To confirm, reply with 'CONFIRM {token}' within {int(effective_ttl)} seconds."
    )


def execute_confirmation(
    token: str,
    session_id: Optional[str] = None,
    expected_operation: Optional[str] = None,
    expected_kwargs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate token binding, session, expiry, and one-time use, then execute."""
    cleaned_token = token.strip().upper().replace("CONFIRM", "").strip()
    now = time.time()
    with _confirmations_lock:
        if cleaned_token in _consumed_tokens:
            _prune_expired_locked(now)
            return {
                "success": False,
                "message": "Confirmation token has already been used (replay rejected).",
            }

        entry = _pending_confirmations.get(cleaned_token)
        if not entry:
            _prune_expired_locked(now)
            return {"success": False, "message": "Invalid or expired confirmation token."}

        if entry.get("consumed"):
            _pending_confirmations.pop(cleaned_token, None)
            return {
                "success": False,
                "message": "Confirmation token has already been used (replay rejected).",
            }

        if now > float(entry.get("expires_at", 0.0)):
            _pending_confirmations.pop(cleaned_token, None)
            _prune_expired_locked(now)
            return {"success": False, "message": "Confirmation token has expired."}

        if session_id is not None and not hmac.compare_digest(
            str(entry.get("session_id", "default")), str(session_id)
        ):
            return {
                "success": False,
                "message": "Confirmation token does not belong to this user session.",
            }

        if expected_operation is not None and entry.get("operation") != expected_operation:
            return {
                "success": False,
                "message": "Confirmation token does not match the requested operation.",
            }

        if expected_kwargs is not None:
            expected_digest = _compute_action_digest(
                expected_operation or str(entry.get("operation")), expected_kwargs
            )
            if not hmac.compare_digest(str(entry.get("action_digest", "")), expected_digest):
                return {
                    "success": False,
                    "message": "Confirmation token arguments do not match the approved action.",
                }

        entry["consumed"] = True
        _consumed_tokens.add(cleaned_token)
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
        return {
            "success": True,
            "message": f"Operation '{entry['operation']}' executed successfully.",
            "result": result,
        }
    except Exception as exc:
        return {"success": False, "message": f"Operation failed during execution: {str(exc)}"}


def cancel_confirmation(token: str) -> bool:
    """Cancel and remove a pending confirmation token if present."""
    cleaned_token = token.strip().upper().replace("CONFIRM", "").strip()
    with _confirmations_lock:
        _prune_expired_locked()
        removed = _pending_confirmations.pop(cleaned_token, None)
        if removed is not None:
            _consumed_tokens.add(cleaned_token)
            return True
        return False
