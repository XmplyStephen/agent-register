"""Closed-Loop Dwell-Time & Rubber-Stamp Escalation Monitor (Apache-2.0).

Aggregates operator ReviewTelemetry from EpistemicAuditEvent streams to detect
checkbox fatigue (suspected rubber-stamping) per workflow and emit adaptive
governance escalation recommendations.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import median
from typing import Dict, List, Literal, Sequence

from agent_register.core.models import EpistemicAuditEvent, ReviewTelemetry

EscalationAction = Literal[
    "none",
    "raise_dwell_threshold",
    "require_assumption_edit_or_note",
    "require_secondary_signoff",
]


@dataclass(frozen=True)
class WorkflowRubberStampStats:
    """Aggregated operator review metrics for a single workflow."""

    workflow_id: str
    reviewed_checkpoints: int
    rubber_stamp_count: int
    rubber_stamp_rate: float
    median_dwell_ms: float
    zero_edit_rate: float


@dataclass(frozen=True)
class EscalationRecommendation:
    """Adaptive control-plane recommendation when checkbox fatigue is detected."""

    workflow_id: str
    action: EscalationAction
    rubber_stamp_rate: float
    recommended_min_dwell_ms: int
    rationale: str


class RubberStampMonitor:
    """Analyzes human review dwell-time telemetry to counter checkbox fatigue."""

    def __init__(
        self,
        warning_rate: float = 0.25,
        critical_rate: float = 0.50,
        min_samples: int = 5,
        base_dwell_ms: int = 2000,
    ) -> None:
        self.warning_rate = warning_rate
        self.critical_rate = critical_rate
        self.min_samples = min_samples
        self.base_dwell_ms = base_dwell_ms
        self._records: Dict[str, List[ReviewTelemetry]] = defaultdict(list)

    def ingest_event(self, event: EpistemicAuditEvent) -> None:
        """Record review telemetry from a completed EpistemicAuditEvent."""
        if event.review_telemetry is not None:
            self._records[event.workflow_id].append(event.review_telemetry)

    def ingest_events(self, events: Sequence[EpistemicAuditEvent]) -> None:
        """Batch-ingest audit events."""
        for event in events:
            self.ingest_event(event)

    def workflow_stats(self, workflow_id: str) -> WorkflowRubberStampStats:
        """Compute aggregate review dwell-time and rubber-stamp metrics for a workflow."""
        items = self._records.get(workflow_id, [])
        n = len(items)
        if n == 0:
            return WorkflowRubberStampStats(
                workflow_id=workflow_id,
                reviewed_checkpoints=0,
                rubber_stamp_count=0,
                rubber_stamp_rate=0.0,
                median_dwell_ms=0.0,
                zero_edit_rate=0.0,
            )

        rubber_stamps = sum(
            1
            for item in items
            if item.suspected_rubber_stamp or item.review_duration_ms < self.base_dwell_ms
        )
        zero_edits = sum(
            1 for item in items if item.assumptions_edited == 0 and not item.override_applied
        )
        dwells = [float(item.review_duration_ms) for item in items]
        return WorkflowRubberStampStats(
            workflow_id=workflow_id,
            reviewed_checkpoints=n,
            rubber_stamp_count=rubber_stamps,
            rubber_stamp_rate=round(rubber_stamps / n, 4),
            median_dwell_ms=round(float(median(dwells)), 1),
            zero_edit_rate=round(zero_edits / n, 4),
        )

    def recommend(self, workflow_id: str) -> EscalationRecommendation:
        """Return an adaptive escalation policy action based on observed review behavior."""
        stats = self.workflow_stats(workflow_id)
        if stats.reviewed_checkpoints < self.min_samples:
            return EscalationRecommendation(
                workflow_id=workflow_id,
                action="none",
                rubber_stamp_rate=stats.rubber_stamp_rate,
                recommended_min_dwell_ms=self.base_dwell_ms,
                rationale=(
                    f"Insufficient samples ({stats.reviewed_checkpoints}/{self.min_samples}) "
                    "to adjust escalation thresholds."
                ),
            )

        if stats.rubber_stamp_rate >= self.critical_rate:
            return EscalationRecommendation(
                workflow_id=workflow_id,
                action="require_secondary_signoff",
                rubber_stamp_rate=stats.rubber_stamp_rate,
                recommended_min_dwell_ms=int(self.base_dwell_ms * 2.0),
                rationale=(
                    f"Critical checkbox fatigue detected ({stats.rubber_stamp_rate:.0%} "
                    f"suspected rubber-stamps, median dwell {stats.median_dwell_ms:.0f} ms). "
                    "Require secondary sign-off or structured verification note."
                ),
            )

        if stats.rubber_stamp_rate >= self.warning_rate:
            action: EscalationAction = (
                "require_assumption_edit_or_note"
                if stats.zero_edit_rate >= 0.80
                else "raise_dwell_threshold"
            )
            return EscalationRecommendation(
                workflow_id=workflow_id,
                action=action,
                rubber_stamp_rate=stats.rubber_stamp_rate,
                recommended_min_dwell_ms=int(self.base_dwell_ms * 1.5),
                rationale=(
                    f"Elevated rubber-stamp rate ({stats.rubber_stamp_rate:.0%}, "
                    f"zero-engagement rate {stats.zero_edit_rate:.0%}). "
                    "Tighten checkpoint friction or audit false-alert volume."
                ),
            )

        return EscalationRecommendation(
            workflow_id=workflow_id,
            action="none",
            rubber_stamp_rate=stats.rubber_stamp_rate,
            recommended_min_dwell_ms=self.base_dwell_ms,
            rationale="Review dwell-time telemetry is within healthy calibration bounds.",
        )
