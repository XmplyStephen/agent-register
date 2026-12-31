"""Epistemic audit event builder and JSONL logger."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Sequence

from agent_register.core.models import (
    EpistemicAuditEvent,
    ReviewTelemetry,
    RoutingContext,
    RoutingDecision,
    ToolEvidence,
    UIAffordancePayload,
)


def build_audit_event(
    context: RoutingContext,
    decision: RoutingDecision,
    affordance: UIAffordancePayload,
    evidence: Sequence[ToolEvidence],
    retry_count: int = 0,
    review_telemetry: Optional[ReviewTelemetry] = None,
    event_id: Optional[str] = None,
    timestamp: Optional[datetime] = None,
) -> EpistemicAuditEvent:
    """Create an immutable EpistemicAuditEvent from a completed enforcer pass."""
    unanchored = sum(
        1
        for issue in affordance.validation_report.issues
        if issue.code in {"UNANCHORED_CLAIM", "UNKNOWN_SOURCE_ID"}
    )
    return EpistemicAuditEvent(
        event_id=event_id or str(uuid.uuid4()),
        timestamp=timestamp or datetime.now(timezone.utc),
        workflow_id=context.workflow_id,
        stakes=context.stakes,
        audience_role=context.audience_role,
        ambiguity=decision.ambiguity,
        selected_register=decision.register_id,
        epistemic_status=affordance.epistemic_status,
        validation_passed=affordance.validation_report.passed,
        retry_count=retry_count,
        conflict_count=len(affordance.output.conflicts),
        data_gap_count=len(affordance.output.data_gaps),
        unanchored_claim_count=unanchored,
        checkpoint_required=affordance.checkpoint_required,
        review_telemetry=review_telemetry,
        source_metadata=[item.metadata for item in evidence],
    )


class AuditLogger:
    """In-memory and optional JSONL file sink for EpistemicAuditEvent records."""

    def __init__(self, jsonl_path: Optional[Path] = None) -> None:
        self.jsonl_path = jsonl_path
        self.events: List[EpistemicAuditEvent] = []

    def record(self, event: EpistemicAuditEvent) -> None:
        self.events.append(event)
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(event.model_dump_json() + "\n")
