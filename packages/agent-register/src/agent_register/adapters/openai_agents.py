"""OpenAI Agents SDK output guardrail adapter for epistemic governance."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional, Sequence, Union

from agent_register.core.enforcer import EnforcerResult, EpistemicEnforcer
from agent_register.core.models import EpistemicOutput, RoutingContext, ToolEvidence


@dataclass
class OpenAIGuardrailOutcome:
    """Result mirroring OpenAI Agents SDK GuardrailFunctionOutput."""

    tripwire_triggered: bool
    output_info: EnforcerResult
    reason: Optional[str] = None


def _parse_candidate(raw: Union[EpistemicOutput, dict[str, Any], str]) -> EpistemicOutput:
    if isinstance(raw, EpistemicOutput):
        return raw
    if isinstance(raw, str):
        return EpistemicOutput.model_validate(json.loads(raw))
    return EpistemicOutput.model_validate(raw)


class OpenAIAgentsGuardrail:
    """Output guardrail enforcing epistemic provenance and conflict surfacing."""

    def __init__(
        self,
        enforcer: EpistemicEnforcer,
        *,
        tripwire_on_validation_error: bool = True,
        tripwire_on_unacknowledged_conflict: bool = False,
    ) -> None:
        self.enforcer = enforcer
        self.tripwire_on_validation_error = tripwire_on_validation_error
        self.tripwire_on_unacknowledged_conflict = tripwire_on_unacknowledged_conflict

    def evaluate(
        self,
        context: RoutingContext,
        evidence: Sequence[ToolEvidence],
        candidate_output: Union[EpistemicOutput, dict[str, Any], str],
        now: Optional[datetime] = None,
    ) -> OpenAIGuardrailOutcome:
        """Validate agent output and return a GuardrailFunctionOutput-compatible outcome."""
        candidate = _parse_candidate(candidate_output)
        result = self.enforcer.enforce(
            context=context,
            evidence=evidence,
            candidate=candidate,
            now=now,
        )

        reasons = []
        if self.tripwire_on_validation_error and not result.validation_report.passed:
            codes = ", ".join(
                i.code for i in result.validation_report.issues if i.severity == "error"
            )
            reasons.append(f"validation_failed({codes})")
        if self.tripwire_on_unacknowledged_conflict and result.affordance.checkpoint_required:
            reasons.append("checkpoint_required")

        return OpenAIGuardrailOutcome(
            tripwire_triggered=len(reasons) > 0,
            output_info=result,
            reason="; ".join(reasons) if reasons else None,
        )

    def as_output_guardrail(
        self,
        context: RoutingContext,
        evidence_provider: Callable[[], Sequence[ToolEvidence]],
    ) -> Any:
        """Return a native `agents.OutputGuardrail` if installed, else an async guardrail callable."""

        async def _guardrail_fn(ctx: Any, agent: Any, agent_output: Any) -> Any:
            outcome = self.evaluate(
                context=context,
                evidence=evidence_provider(),
                candidate_output=agent_output,
            )
            try:
                from agents import GuardrailFunctionOutput

                return GuardrailFunctionOutput(
                    output_info=outcome.output_info.affordance.model_dump(mode="json"),
                    tripwire_triggered=outcome.tripwire_triggered,
                )
            except ImportError:
                return outcome

        try:
            from agents import OutputGuardrail

            return OutputGuardrail(guardrail_function=_guardrail_fn)
        except ImportError:
            return _guardrail_fn
