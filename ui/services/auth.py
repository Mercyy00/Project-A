"""Session authentication, origin validation, and endpoint authorization for VAJRA API.

Enforces authentication independently of CORS:
- Generates a per-process cryptographic session token (or reads `VAJRA_API_TOKEN`).
- Validates `Origin` headers against trusted local origins.
- Distinguishes `read` vs `privileged` authorization scopes at endpoint level.
- Authenticates WebSocket connections before accepting frames.
"""

from __future__ import annotations

import hmac
import os
import secrets
from typing import Optional
from urllib.parse import urlparse

from fastapi import Depends, Header, HTTPException, Query, Request, WebSocket, status

_SESSION_TOKEN: str = os.getenv("VAJRA_API_TOKEN") or secrets.token_urlsafe(32)
_READ_ONLY_TOKEN: Optional[str] = os.getenv("VAJRA_READ_TOKEN") or None

_TRUSTED_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


def get_session_token() -> str:
    """Return the active session token for the local VAJRA server."""
    env_tok = os.getenv("VAJRA_API_TOKEN")
    return env_tok if env_tok else _SESSION_TOKEN


def is_auth_enforced() -> bool:
    """Return True when strict auth is enforced (always in production; opt-in in pytest)."""
    if os.getenv("VAJRA_ENFORCE_AUTH") == "1" or os.getenv("VAJRA_API_TOKEN"):
        return True
    if os.getenv("PYTEST_CURRENT_TEST"):
        return False
    return True


def is_allowed_origin(origin: Optional[str]) -> bool:
    """Validate an HTTP/WebSocket Origin header independently of CORS."""
    if not origin:
        return True
    if origin == "null" or origin.startswith("file://"):
        return True
    try:
        parsed = urlparse(origin)
        host = (parsed.hostname or "").lower()
        return parsed.scheme in {"http", "https", "ws", "wss"} and host in _TRUSTED_HOSTS
    except Exception:
        return False


def _extract_token(
    x_vajra_token: Optional[str] = None,
    authorization: Optional[str] = None,
    token_query: Optional[str] = None,
) -> Optional[str]:
    if x_vajra_token:
        return x_vajra_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    if token_query:
        return token_query.strip()
    return None


def _verify_token_scope(provided: Optional[str], required_scope: str) -> bool:
    if not provided:
        return False
    admin_tok = get_session_token()
    if hmac.compare_digest(provided, admin_tok):
        return True
    if required_scope == "read" and _READ_ONLY_TOKEN:
        return hmac.compare_digest(provided, _READ_ONLY_TOKEN)
    return False


async def require_read_auth(
    request: Request,
    x_vajra_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
) -> str:
    """FastAPI dependency enforcing origin validation and at least `read` scope."""
    origin = request.headers.get("origin")
    if not is_allowed_origin(origin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Untrusted request origin.")

    if not is_auth_enforced():
        return "test-bypass"

    provided = _extract_token(x_vajra_token, authorization, token)
    if not _verify_token_scope(provided, "read"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid VAJRA session token.",
        )
    return "read"


async def require_privileged_auth(
    request: Request,
    x_vajra_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
) -> str:
    """FastAPI dependency enforcing origin validation and `privileged` scope."""
    origin = request.headers.get("origin")
    if not is_allowed_origin(origin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Untrusted request origin.")

    if not is_auth_enforced():
        return "test-bypass"

    provided = _extract_token(x_vajra_token, authorization, token)
    if not _verify_token_scope(provided, "privileged"):
        if provided and _verify_token_scope(provided, "read"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Privileged scope required for this operation.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid VAJRA session token.",
        )
    return "privileged"


async def verify_websocket_auth(websocket: WebSocket) -> bool:
    """Validate WebSocket Origin and session token before accepting traffic."""
    origin = websocket.headers.get("origin")
    if not is_allowed_origin(origin):
        await websocket.close(code=4403, reason="Untrusted WebSocket origin")
        return False

    if not is_auth_enforced():
        return True

    provided = _extract_token(
        x_vajra_token=websocket.headers.get("x-vajra-token"),
        authorization=websocket.headers.get("authorization"),
        token_query=websocket.query_params.get("token"),
    )
    if not _verify_token_scope(provided, "privileged"):
        await websocket.close(code=4401, reason="Unauthorized WebSocket connection")
        return False
    return True
