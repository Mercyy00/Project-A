"""Formal task execution lifecycle state machine for Project JARVIS (VAJRA).

Models explicit lifecycle states:
    PLANNING -> APPROVAL -> EXECUTION -> VALIDATION -> COMPLETED / FAILED / CANCELLED
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Dict, List, Optional, Set
import uuid


class ExecutionState(str, Enum):
    """Explicit task execution lifecycle states."""

    PLANNING = "PLANNING"
    APPROVAL = "APPROVAL"
    EXECUTION = "EXECUTION"
    VALIDATION = "VALIDATION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


_VALID_TRANSITIONS: Dict[ExecutionState, Set[ExecutionState]] = {
    ExecutionState.PLANNING: {
        ExecutionState.APPROVAL,
        ExecutionState.EXECUTION,
        ExecutionState.FAILED,
        ExecutionState.CANCELLED,
    },
    ExecutionState.APPROVAL: {
        ExecutionState.EXECUTION,
        ExecutionState.FAILED,
        ExecutionState.CANCELLED,
    },
    ExecutionState.EXECUTION: {
        ExecutionState.VALIDATION,
        ExecutionState.COMPLETED,
        ExecutionState.FAILED,
        ExecutionState.CANCELLED,
    },
    ExecutionState.VALIDATION: {
        ExecutionState.COMPLETED,
        ExecutionState.FAILED,
        ExecutionState.CANCELLED,
    },
    ExecutionState.COMPLETED: set(),
    ExecutionState.FAILED: set(),
    ExecutionState.CANCELLED: set(),
}


@dataclass(frozen=True)
class StateTransition:
    """Immutable audit record of a single lifecycle state transition."""

    from_state: Optional[ExecutionState]
    to_state: ExecutionState
    timestamp: float
    detail: str = ""


@dataclass
class ExecutionTracker:
    """Tracks and validates a task's progression through the execution lifecycle."""

    execution_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: ExecutionState = ExecutionState.PLANNING
    history: List[StateTransition] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.history:
            self.history.append(
                StateTransition(
                    from_state=None,
                    to_state=self.state,
                    timestamp=time.time(),
                    detail="Task initialized",
                )
            )

    def transition(self, to_state: ExecutionState, detail: str = "") -> ExecutionState:
        """Transition to `to_state` if valid, otherwise raise ValueError."""
        allowed = _VALID_TRANSITIONS.get(self.state, set())
        if to_state not in allowed:
            raise ValueError(
                f"Invalid lifecycle transition: {self.state.value} -> {to_state.value}"
            )
        prev = self.state
        self.state = to_state
        self.history.append(
            StateTransition(
                from_state=prev,
                to_state=to_state,
                timestamp=time.time(),
                detail=detail,
            )
        )
        return self.state

    def is_terminal(self) -> bool:
        """Return True if the task has reached COMPLETED, FAILED, or CANCELLED."""
        return self.state in {
            ExecutionState.COMPLETED,
            ExecutionState.FAILED,
            ExecutionState.CANCELLED,
        }
