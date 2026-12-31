"""Deterministic partial/degraded/failed tool-call completeness validator."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Sequence

from agent_register.core.models import (
    CompletenessStatus,
    DataGap,
    EpistemicOutput,
    RoutingDecision,
    ToolEvidence,
    ValidationIssue,
)
from agent_register.validators.base import BaseValidator, ValidatorResult


class CompletenessValidator(BaseValidator):
    """Ensures partial, degraded, or failed upstream tool calls are never silently ignored."""

    name = "validator:completeness"

    def validate(
        self,
        decision: RoutingDecision,
        output: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: datetime,
    ) -> ValidatorResult:
        result = ValidatorResult()
        disclosed_sources = {gap.source_id for gap in output.data_gaps}

        for item in evidence:
            meta = item.metadata
            if meta.completeness == CompletenessStatus.COMPLETE:
                continue

            reason: Literal["partial_data", "tool_failed"] = (
                "tool_failed" if meta.completeness == CompletenessStatus.FAILED else "partial_data"
            )
            detail = f": {meta.error_detail}" if meta.error_detail else ""

            if meta.source_id not in disclosed_sources:
                result.issues.append(
                    ValidationIssue(
                        code="UNDISCLOSED_INCOMPLETE_SOURCE",
                        severity="error" if decision.require_provenance else "warning",
                        validator=self.name,
                        message=(
                            f"Source '{meta.source_id}' ({meta.source_label}) returned "
                            f"completeness='{meta.completeness.value}'{detail} without disclosure."
                        ),
                        field_path="data_gaps",
                    )
                )
                result.injected_data_gaps.append(
                    DataGap(
                        gap_id=f"gap_{reason}_{meta.source_id}",
                        source_id=meta.source_id,
                        reason=reason,
                        description=(
                            f"{meta.source_label} returned {meta.completeness.value} data{detail}."
                        ),
                        detected_by=self.name,
                    )
                )

        return result
