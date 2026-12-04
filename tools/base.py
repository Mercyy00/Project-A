from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class ToolResult(BaseModel):
    """Standardized response returned by all Jarvis/VAJRA tools."""

    success: bool = Field(description="True if tool executed successfully, False otherwise")
    data: Any = Field(default=None, description="Structured payload or output data")
    message: str = Field(description="Human and LLM readable summary of execution result")
    error_code: Optional[str] = Field(
        default=None,
        description="Machine-readable error code when success is False (e.g. TIMEOUT, VALIDATION_ERROR)",
    )
    execution_id: Optional[str] = Field(
        default=None,
        description="Unique execution identifier for tracing and idempotency",
    )
    retryable: bool = Field(
        default=False,
        description="True when a failed execution is safe/useful to retry",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Structured execution metadata (timing, source, verification, etc.)",
    )

    def to_llm_string(self) -> str:
        """Format the result as a clear string for the LLM context."""
        status = "SUCCESS" if self.success else "FAILED"
        code_str = f" ({self.error_code})" if (not self.success and self.error_code) else ""
        data_str = f"\nData: {self.data}" if self.data is not None else ""
        return f"[{status}{code_str}] {self.message}{data_str}"


class BaseTool:
    """Base class for all Jarvis system & automation tools."""

    name: str = ""
    description: str = ""

    def run(self, **kwargs: Any) -> ToolResult:
        """Execute the tool logic and return a ToolResult."""
        raise NotImplementedError("Subclasses must implement run()")

    def get_schema(self) -> Dict[str, Any]:
        """Returns JSON schema definition for LLM tool/function calling."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }
