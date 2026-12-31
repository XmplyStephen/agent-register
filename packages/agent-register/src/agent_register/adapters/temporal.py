"""Temporal durable epistemic verification activity and HITL checkpoint gate."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from agent_register.core.enforcer import EpistemicEnforcer
from agent_register.core.models import (
    EpistemicAuditEvent,
    EpistemicOutput,
    ReviewTelemetry,
    RoutingContext,
    ToolEvidence,
    UIAffordancePayload,
)
from agent_register.core.telemetry import build_audit_event


class CheckpointDecision(BaseModel):
    """Human-in-the-loop signal payload delivered to resume a paused Temporal workflow."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    confirmed_checkpoint_ids: List[str] = Field(default_factory=list)
    review_telemetry: ReviewTelemetry
    reviewer_notes: Optional[str] = None
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EpistemicActivityInput(BaseModel):
    """JSON-serializable input payload for durable Temporal activity execution."""

    model_config = ConfigDict(extra="forbid")

    context: RoutingContext
    evidence: List[ToolEvidence]
    candidate_output: EpistemicOutput
    reference_time: Optional[datetime] = None


class EpistemicActivityOutput(BaseModel):
    """JSON-serializable output payload stored in Temporal workflow history."""

    model_config = ConfigDict(extra="forbid")

    affordance: UIAffordancePayload
    audit_event: EpistemicAuditEvent
    requires_hitl_pause: bool


class EpistemicVerificationActivity:
    """Durable pre-delivery activity wrapping EpistemicEnforcer.

    Can be registered directly as a Temporal `@activity.defn` method or invoked in
    local async tests without requiring a live Temporal server.
    """

    def __init__(self, enforcer: EpistemicEnforcer) -> None:
        self.enforcer = enforcer

    async def verify_epistemic_output(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Run deterministic epistemic verification and return a replay-safe JSON dict."""
        req = EpistemicActivityInput.model_validate(payload)
        res = self.enforcer.enforce(
            context=req.context,
            evidence=req.evidence,
            candidate=req.candidate_output,
            now=req.reference_time,
        )
        out = EpistemicActivityOutput(
            affordance=res.affordance,
            audit_event=res.audit_event,
            requires_hitl_pause=res.affordance.checkpoint_required,
        )
        return out.model_dump(mode="json")


class EpistemicHITLGate:
    """Signal-driven HITL checkpoint gate compatible with Temporal wait_condition or asyncio."""

    def __init__(self, rubber_stamp_threshold_ms: int = 2000) -> None:
        self.rubber_stamp_threshold_ms = rubber_stamp_threshold_ms
        self._decision: Optional[CheckpointDecision] = None
        self._event: asyncio.Event = asyncio.Event()

    def submit_signal(self, decision: CheckpointDecision) -> None:
        """Deliver a human sign-off signal to release the checkpoint gate."""
        enriched = decision.model_copy(deep=True)
        if enriched.review_telemetry.review_duration_ms < self.rubber_stamp_threshold_ms:
            enriched.review_telemetry.suspected_rubber_stamp = True
        self._decision = enriched
        self._event.set()

    @property
    def is_resolved(self) -> bool:
        return self._decision is not None

    async def wait_for_checkpoint(
        self,
        context: RoutingContext,
        evidence: Sequence[ToolEvidence],
        affordance: UIAffordancePayload,
        *,
        timeout_seconds: Optional[float] = None,
    ) -> Tuple[bool, Optional[CheckpointDecision], EpistemicAuditEvent]:
        """Pause until human sign-off when `affordance.checkpoint_required` is True.

        Clean concordant cases (`checkpoint_required == False`) bypass the pause immediately.
        """
        if not affordance.checkpoint_required:
            audit = build_audit_event(
                context=context,
                decision=self._synthetic_decision_from_affordance(affordance, context),
                affordance=affordance,
                evidence=evidence,
            )
            return True, None, audit

        if timeout_seconds is not None:
            await asyncio.wait_for(self._event.wait(), timeout=timeout_seconds)
        else:
            await self._event.wait()

        assert self._decision is not None
        required_ids = {c.checkpoint_id for c in affordance.checkpoints if c.required}
        confirmed_ids = set(self._decision.confirmed_checkpoint_ids)
        all_confirmed = required_ids.issubset(confirmed_ids)
        approved = self._decision.approved and all_confirmed

        audit = build_audit_event(
            context=context,
            decision=self._synthetic_decision_from_affordance(affordance, context),
            affordance=affordance,
            evidence=evidence,
            review_telemetry=self._decision.review_telemetry,
            timestamp=self._decision.decided_at,
        )
        return approved, self._decision, audit

    @staticmethod
    def _synthetic_decision_from_affordance(
        affordance: UIAffordancePayload,
        context: RoutingContext,
    ) -> Any:
        from agent_register.core.models import EvidenceAmbiguity, RoutingDecision

        ambiguity = (
            EvidenceAmbiguity.CONFLICTING
            if affordance.epistemic_status == "conflict_detected"
            else (
                EvidenceAmbiguity.INCOMPLETE
                if affordance.epistemic_status == "degraded_evidence"
                else EvidenceAmbiguity.DETERMINISTIC
            )
        )
        return RoutingDecision(
            register_id=affordance.register_id,
            ambiguity=ambiguity,
            require_provenance=True,
            require_counter_hypotheses=False,
            require_checkpoint_on_issue=affordance.checkpoint_required,
            clean_fast_path=(affordance.epistemic_status == "concordant"),
            matched_rule_id="temporal_hitl_gate",
            rationale=f"Temporal HITL gate for workflow {context.workflow_id}",
        )
