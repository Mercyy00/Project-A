"""Structured task planner for multi-step Project JARVIS (VAJRA) requests.

Generates explicit `ExecutionPlan` objects with ordered `PlanStep` items,
dependency edges (`depends_on`), and verifiable `completion_criteria`.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    """A single structured step within an ExecutionPlan."""

    step_id: str
    description: str
    tool_name: str
    args: Dict[str, Any] = Field(default_factory=dict)
    depends_on: List[str] = Field(default_factory=list)
    completion_criteria: str
    status: str = Field(default="pending")


class ExecutionPlan(BaseModel):
    """Structured multi-step plan with dependencies and completion criteria."""

    plan_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    goal: str
    steps: List[PlanStep] = Field(default_factory=list)

    def ready_steps(self) -> List[PlanStep]:
        """Return pending steps whose `depends_on` dependencies are all completed."""
        completed_ids = {s.step_id for s in self.steps if s.status == "completed"}
        return [
            s
            for s in self.steps
            if s.status == "pending" and all(dep in completed_ids for dep in s.depends_on)
        ]


class TaskPlanner:
    """Decomposes multi-action requests into structured, verifiable ExecutionPlans."""

    _CLAUSE_SPLIT = re.compile(
        r"\s+(?:and\s+(?:then|also)\s+|then\s+|also\s+|and\s+"
        r"(?=(?:open|launch|start|search|create|make|write|read|close|send|check)\b))",
        flags=re.IGNORECASE,
    )

    def build_plan(self, user_request: str) -> Optional[ExecutionPlan]:
        """Build a structured ExecutionPlan if `user_request` has multiple clauses."""
        cleaned = (user_request or "").strip()
        if not cleaned:
            return None

        clauses = [c.strip(" ,.") for c in self._CLAUSE_SPLIT.split(cleaned) if c.strip(" ,.")]
        if len(clauses) < 2:
            return None

        steps: List[PlanStep] = []
        prev_id: Optional[str] = None
        for idx, clause in enumerate(clauses, start=1):
            step_id = f"step_{idx}"
            tool_name, args, criteria = self._map_clause(clause)
            steps.append(
                PlanStep(
                    step_id=step_id,
                    description=clause,
                    tool_name=tool_name,
                    args=args,
                    depends_on=[prev_id] if prev_id else [],
                    completion_criteria=criteria,
                )
            )
            prev_id = step_id

        return ExecutionPlan(goal=cleaned, steps=steps)

    @staticmethod
    def _map_clause(clause: str) -> tuple[str, Dict[str, Any], str]:
        lower = clause.casefold()
        if any(w in lower for w in ("search ", "google ", "look up ")):
            query = re.sub(
                r"^(?:search(?:\s+for)?|google|look\s+up)\s+", "", clause, flags=re.IGNORECASE
            ).strip()
            return "search_web", {"query": query or clause}, "Search returns non-empty results"
        if any(w in lower for w in ("open ", "launch ", "start ")):
            target = re.sub(
                r"^(?:open|launch|start)\s+(?:the\s+)?", "", clause, flags=re.IGNORECASE
            ).strip()
            return "open_app", {"app_name": target}, f"Application or target '{target}' launched"
        if any(w in lower for w in ("create ", "make ", "generate ")) and "pdf" in lower:
            return "create_document", {"topic": clause, "kind": "pdf"}, "Output PDF file exists and is non-empty"
        if "read " in lower and "file" in lower:
            return "read_file", {"file_path": clause}, "File content retrieved"
        return "run_command", {"command": clause}, f"Step '{clause}' completes with success=True"
