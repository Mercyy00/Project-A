"""Structured error logging and actionable error-reporting helpers."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, Optional

from tools.base import ToolResult


def log_structured_error(
    logger: logging.Logger,
    error_code: str,
    message: str,
    exc: Optional[BaseException] = None,
    **context: Any,
) -> Dict[str, Any]:
    """Emit a structured JSON-formatted error log with contextual metadata."""
    payload: Dict[str, Any] = {
        "timestamp": round(time.time(), 3),
        "error_code": error_code,
        "message": message,
        "context": {k: v for k, v in context.items() if v is not None},
    }
    if exc is not None:
        payload["exception_type"] = type(exc).__name__
        payload["exception_detail"] = str(exc)

    logger.error("STRUCTURED_ERROR %s", json.dumps(payload, default=str))
    return payload


def actionable_error_result(
    logger: logging.Logger,
    error_code: str,
    user_message: str,
    execution_id: Optional[str] = None,
    retryable: bool = False,
    exc: Optional[BaseException] = None,
    **context: Any,
) -> ToolResult:
    """Log a structured error and return a standardized, actionable ToolResult."""
    log_structured_error(logger, error_code=error_code, message=user_message, exc=exc, execution_id=execution_id, **context)
    return ToolResult(
        success=False,
        data=None,
        message=user_message,
        error_code=error_code,
        execution_id=execution_id,
        retryable=retryable,
        metadata={"context": context},
    )
