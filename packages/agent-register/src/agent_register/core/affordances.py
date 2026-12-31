"""Headless UI Affordance Compiler (Layer 3).

Translates validated EpistemicOutput + RoutingDecision into deterministic frontend directives
while preserving a frictionless view on clean concordant cases to avoid alert fatigue.
"""

from __future__ import annotations

from typing import List, Literal, Optional, Sequence

from agent_register.core.models import (
    CheckpointItem,
    ConflictSeverity,
    DisplayMode,
    EpistemicOutput,
    RoutingDecision,
    ToolEvidence,
    UIAffordancePayload,
    ValidationReport,
)
from agent_register.core.registers import get_register_spec

_SEVERITY_ORDER = {
    ConflictSeverity.LOW: 1,
    ConflictSeverity.MEDIUM: 2,
    ConflictSeverity.HIGH: 3,
    ConflictSeverity.CRITICAL: 4,
}


def _max_conflict_severity(output: EpistemicOutput) -> Optional[ConflictSeverity]:
    if not output.conflicts:
        return None
    return max(output.conflicts, key=lambda c: _SEVERITY_ORDER[c.severity]).severity


def compile_ui_affordance(
    decision: RoutingDecision,
    output: EpistemicOutput,
    validation_report: ValidationReport,
    evidence: Sequence[ToolEvidence],
) -> UIAffordancePayload:
    """Compile a headless UIAffordancePayload for any frontend or study viewer."""
    spec = get_register_spec(decision.register_id)
    has_conflicts = len(output.conflicts) > 0
    has_gaps = len(output.data_gaps) > 0
    has_unverified_assumptions = any(a.requires_confirmation for a in output.assumptions)
    max_severity = _max_conflict_severity(output)

    epistemic_status: Literal["concordant", "provisional", "conflict_detected", "degraded_evidence"]
    if has_conflicts:
        epistemic_status = "conflict_detected"
    elif has_gaps:
        epistemic_status = "degraded_evidence"
    elif has_unverified_assumptions or not validation_report.passed:
        epistemic_status = "provisional"
    else:
        epistemic_status = "concordant"

    # Anti-alert-fatigue design: only escalate to conflict banner & hard checkpoints
    # on genuine conflicts, data gaps, or validation failures — step back to frictionless
    # display when records agree and are fresh.
    checkpoints: List[CheckpointItem] = []
    if decision.require_checkpoint_on_issue and (has_conflicts or has_gaps):
        for conflict in output.conflicts:
            action = (
                conflict.recommended_action or f"Verified and resolved conflict: {conflict.summary}"
            )
            checkpoints.append(
                CheckpointItem(
                    checkpoint_id=f"chk_{conflict.conflict_id}",
                    label=action,
                    required=True,
                    related_conflict_ids=[conflict.conflict_id],
                )
            )
        if has_gaps and not has_conflicts:
            gap_ids = [g.gap_id for g in output.data_gaps]
            checkpoints.append(
                CheckpointItem(
                    checkpoint_id="chk_data_gaps",
                    label="Acknowledged stale or incomplete upstream feeds before acting.",
                    required=True,
                    related_gap_ids=gap_ids,
                )
            )

    if epistemic_status == "concordant" and decision.clean_fast_path:
        display_mode = (
            DisplayMode.PROCEDURAL_LOG
            if spec.default_display_mode == DisplayMode.PROCEDURAL_LOG
            else DisplayMode.FINAL
        )
    elif has_conflicts or has_gaps or has_unverified_assumptions:
        display_mode = DisplayMode.WORKING_DRAFT
    else:
        display_mode = spec.default_display_mode

    return UIAffordancePayload(
        register_id=decision.register_id,
        epistemic_status=epistemic_status,
        display_mode=display_mode,
        conflict_banner=(has_conflicts or has_gaps),
        conflict_severity=max_severity,
        highlight_assumptions=len(output.assumptions) > 0,
        checkpoint_required=len(checkpoints) > 0,
        checkpoints=checkpoints,
        output=output,
        validation_report=validation_report,
        source_catalog=[item.metadata for item in evidence],
    )
