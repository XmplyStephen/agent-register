"""CrewAI task guardrail adapter for supervisor/synthesizer handoff enforcement."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable, Optional, Sequence, Tuple

from agent_register.core.enforcer import EnforcerResult, EpistemicEnforcer
from agent_register.core.models import EpistemicOutput, RoutingContext, ToolEvidence


def _extract_crewai_candidate(task_output: Any) -> EpistemicOutput:
    """Parse EpistemicOutput from a CrewAI TaskOutput (`.pydantic`, `.json_dict`, or `.raw`)."""
    if isinstance(task_output, EpistemicOutput):
        return task_output
    pydantic_val = getattr(task_output, "pydantic", None)
    if isinstance(pydantic_val, EpistemicOutput):
        return pydantic_val
    json_dict = getattr(task_output, "json_dict", None)
    if isinstance(json_dict, dict):
        return EpistemicOutput.model_validate(json_dict)
    raw = getattr(task_output, "raw", task_output)
    if isinstance(raw, str):
        return EpistemicOutput.model_validate(json.loads(raw))
    if isinstance(raw, dict):
        return EpistemicOutput.model_validate(raw)
    raise ValueError(f"Unsupported CrewAI task output type: {type(task_output).__name__}")


class CrewAISupervisorGuardrail:
    """Implements CrewAI's `(is_valid: bool, result_or_error)` guardrail contract."""

    def __init__(
        self,
        enforcer: EpistemicEnforcer,
        context: RoutingContext,
        evidence_provider: Callable[[], Sequence[ToolEvidence]],
        now_provider: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.enforcer = enforcer
        self.context = context
        self.evidence_provider = evidence_provider
        self.now_provider = now_provider
        self.last_result: Optional[EnforcerResult] = None

    def __call__(self, task_output: Any) -> Tuple[bool, Any]:
        """Validate a CrewAI supervisor output.

        Returns `(True, affordance_json)` when validation passes, or
        `(False, actionable_feedback_str)` so CrewAI triggers a corrective retry.
        """
        try:
            candidate = _extract_crewai_candidate(task_output)
        except Exception as exc:
            return (
                False,
                f"Output could not be parsed as EpistemicOutput JSON: {exc}",
            )

        now = self.now_provider() if self.now_provider is not None else None
        result = self.enforcer.enforce(
            context=self.context,
            evidence=self.evidence_provider(),
            candidate=candidate,
            now=now,
        )
        self.last_result = result

        if not result.validation_report.passed:
            error_lines = [
                f"- [{issue.code}] {issue.message}"
                for issue in result.validation_report.issues
                if issue.severity == "error"
            ]
            feedback = (
                "Epistemic guardrail blocked delivery. Fix the following issues and return valid "
                "EpistemicOutput JSON:\n" + "\n".join(error_lines)
            )
            return False, feedback

        return True, result.affordance.model_dump(mode="json")
