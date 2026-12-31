"""Deterministic feed staleness validator."""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from agent_register.core.models import (
    DataGap,
    EpistemicOutput,
    RoutingDecision,
    ToolEvidence,
    ValidationIssue,
)
from agent_register.validators.base import BaseValidator, ValidatorResult


class StalenessValidator(BaseValidator):
    """Verifies that stale tool feeds (age > ttl_seconds) are explicitly disclosed in data_gaps."""

    name = "validator:staleness"

    def validate(
        self,
        decision: RoutingDecision,
        output: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> ValidatorResult:
        result = ValidatorResult()
        disclosed_stale_sources = {
            gap.source_id for gap in output.data_gaps if gap.reason == "stale_feed"
        }

        for item in evidence:
            meta = item.metadata
            if not meta.is_stale(now):
                continue

            stale_hours = meta.staleness_hours(now)
            if meta.source_id not in disclosed_stale_sources:
                result.issues.append(
                    ValidationIssue(
                        code="UNDISCLOSED_STALE_FEED",
                        severity="error" if decision.require_provenance else "warning",
                        validator=self.name,
                        message=(
                            f"Source '{meta.source_id}' ({meta.source_label}) is stale "
                            f"({stale_hours}h since last sync) but was not disclosed in data_gaps."
                        ),
                        field_path="data_gaps",
                    )
                )
                result.injected_data_gaps.append(
                    DataGap(
                        gap_id=f"gap_stale_{meta.source_id}",
                        source_id=meta.source_id,
                        reason="stale_feed",
                        description=(
                            f"{meta.source_label} has not synced in {stale_hours} hours "
                            f"(last synced {meta.synced_at.isoformat()})."
                        ),
                        staleness_hours=stale_hours,
                        detected_by=self.name,
                    )
                )

        return result
