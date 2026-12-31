"""Google ADK (Agent Development Kit) lifecycle callback adapter."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, List, Optional, Tuple, Union

from agent_register.adapters.mcp import extract_tool_evidence
from agent_register.core.enforcer import EnforcerResult, EpistemicEnforcer
from agent_register.core.models import (
    EpistemicOutput,
    RoutingContext,
    RoutingDecision,
    ToolEvidence,
)


class GoogleADKEpistemicCallbacks:
    """Provides `after_tool`, `before_model`, and `after_model` callbacks for Google ADK agents."""

    def __init__(self, enforcer: EpistemicEnforcer) -> None:
        self.enforcer = enforcer
        self._evidence: List[ToolEvidence] = []
        self._last_decision: Optional[RoutingDecision] = None

    @property
    def evidence(self) -> List[ToolEvidence]:
        return list(self._evidence)

    def reset(self) -> None:
        """Reset per-turn captured evidence and routing state."""
        self._evidence.clear()
        self._last_decision = None

    def after_tool_callback(
        self,
        tool_name: str,
        tool_response: Any,
        *,
        fallback_now: Optional[datetime] = None,
    ) -> ToolEvidence:
        """Capture and normalize tool responses returned during an ADK tool turn."""
        ev = extract_tool_evidence(
            tool_name=tool_name,
            raw_result=tool_response,
            fallback_now=fallback_now,
        )
        self._evidence.append(ev)
        return ev

    def before_model_callback(
        self,
        context: RoutingContext,
        base_system_instruction: str,
        *,
        now: Optional[datetime] = None,
    ) -> Tuple[str, RoutingDecision]:
        """Inject register directives and captured evidence metadata into system instructions."""
        decision, instructions, _ = self.enforcer.prepare(
            context=context,
            evidence=self._evidence,
            now=now,
        )
        self._last_decision = decision
        augmented = f"{base_system_instruction.rstrip()}\n\n{instructions}"
        return augmented, decision

    def after_model_callback(
        self,
        context: RoutingContext,
        candidate_output: Union[EpistemicOutput, dict[str, Any], str],
        *,
        now: Optional[datetime] = None,
    ) -> EnforcerResult:
        """Enforce provenance, staleness, and domain conflict validation on ADK model output."""
        if isinstance(candidate_output, EpistemicOutput):
            parsed = candidate_output
        elif isinstance(candidate_output, str):
            parsed = EpistemicOutput.model_validate(json.loads(candidate_output))
        else:
            parsed = EpistemicOutput.model_validate(candidate_output)

        return self.enforcer.enforce(
            context=context,
            evidence=self._evidence,
            candidate=parsed,
            now=now,
        )
