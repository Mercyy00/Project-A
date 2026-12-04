"""Independent post-execution task verification stage for Project JARVIS (VAJRA).

Verifies that the user's objective was actually achieved (e.g., created files
exist on disk and are non-empty, all plan steps succeeded) rather than trusting
tool success flags blindly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from core.task_planner import ExecutionPlan
from tools.base import ToolResult


class VerificationResult(BaseModel):
    """Structured outcome of independent post-execution verification."""

    verified: bool
    checks_passed: List[str] = Field(default_factory=list)
    checks_failed: List[str] = Field(default_factory=list)
    summary: str


class TaskVerifier:
    """Independently verifies post-conditions of executed tools and plans."""

    def verify(
        self,
        tool_results: List[ToolResult],
        plan: Optional[ExecutionPlan] = None,
    ) -> VerificationResult:
        """Verify tool results and optional ExecutionPlan post-conditions."""
        passed: List[str] = []
        failed: List[str] = []

        if not tool_results:
            failed.append("No tool results were produced for verification.")
            return VerificationResult(
                verified=False,
                checks_passed=passed,
                checks_failed=failed,
                summary="Verification failed: no tool executions recorded.",
            )

        for idx, res in enumerate(tool_results, start=1):
            label = res.execution_id or f"step_{idx}"
            if not res.success:
                failed.append(f"{label}: tool reported failure ({res.error_code or 'ERROR'}): {res.message}")
                continue

            passed.append(f"{label}: tool returned success=True")

            # Independent filesystem post-condition check for file-producing tools
            if isinstance(res.data, dict):
                file_path = res.data.get("file_path") or res.data.get("output_path")
                if isinstance(file_path, str) and file_path.strip():
                    target = Path(file_path)
                    if target.exists() and target.is_file() and target.stat().st_size > 0:
                        passed.append(f"{label}: verified output file exists and is non-empty ({target.name})")
                    else:
                        failed.append(f"{label}: expected output file missing or empty ({file_path})")

        if plan is not None:
            incomplete = [s.step_id for s in plan.steps if s.status not in ("completed", "verified")]
            if incomplete:
                failed.append(f"Plan '{plan.plan_id}' has incomplete steps: {', '.join(incomplete)}")
            else:
                passed.append(f"Plan '{plan.plan_id}' completed all {len(plan.steps)} steps")

        verified = len(failed) == 0
        summary = (
            f"Verified ({len(passed)} checks passed)."
            if verified
            else f"Verification failed ({len(failed)} failed, {len(passed)} passed)."
        )
        return VerificationResult(
            verified=verified,
            checks_passed=passed,
            checks_failed=failed,
            summary=summary,
        )
