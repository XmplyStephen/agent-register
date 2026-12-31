"""Framework-agnostic Epistemic Enforcer (Pre- & Post-Inference Middleware)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, List, Optional, Sequence

from agent_register.core.affordances import compile_ui_affordance
from agent_register.core.models import (
    DetectedConflict,
    EpistemicAuditEvent,
    EpistemicOutput,
    RoutingContext,
    RoutingDecision,
    ToolEvidence,
    UIAffordancePayload,
    ValidationIssue,
    ValidationReport,
)
from agent_register.core.policy import ContextRouter
from agent_register.core.registers import get_register_spec
from agent_register.core.telemetry import AuditLogger, build_audit_event
from agent_register.validators.base import BaseValidator
from agent_register.validators.completeness import CompletenessValidator
from agent_register.validators.provenance import ProvenanceValidator
from agent_register.validators.staleness import StalenessValidator


@dataclass
class EnforcerResult:
    """Complete result returned by EpistemicEnforcer."""

    decision: RoutingDecision
    output: EpistemicOutput
    validation_report: ValidationReport
    affordance: UIAffordancePayload
    audit_event: EpistemicAuditEvent
    retry_count: int = 0


def default_generic_validators() -> List[BaseValidator]:
    """Return the domain-agnostic deterministic validator stack."""
    return [
        StalenessValidator(),
        CompletenessValidator(),
        ProvenanceValidator(),
    ]


class EpistemicEnforcer:
    """Pre-inference instruction builder and post-inference deterministic validator."""

    def __init__(
        self,
        router: Optional[ContextRouter] = None,
        validators: Optional[Sequence[BaseValidator]] = None,
        audit_logger: Optional[AuditLogger] = None,
        max_revisions: int = 1,
    ) -> None:
        self.router = router if router is not None else ContextRouter()
        self.validators: List[BaseValidator] = (
            list(validators) if validators is not None else default_generic_validators()
        )
        self.audit_logger = audit_logger
        self.max_revisions = max(0, max_revisions)

    def pre_scan_conflicts(
        self,
        evidence: Sequence[ToolEvidence],
        now: Optional[datetime] = None,
    ) -> List[DetectedConflict]:
        """Run deterministic pre-inference conflict checks (e.g., domain validator packs)."""
        ref_time = now if now is not None else datetime.now(timezone.utc)
        found: List[DetectedConflict] = []
        for validator in self.validators:
            found.extend(validator.pre_scan_conflicts(evidence, now=ref_time))
        return found

    def prepare(
        self,
        context: RoutingContext,
        evidence: Sequence[ToolEvidence],
        now: Optional[datetime] = None,
    ) -> tuple[RoutingDecision, str, List[DetectedConflict]]:
        """Route context and build pre-inference register instructions."""
        ref_time = now if now is not None else datetime.now(timezone.utc)
        pre_conflicts = self.pre_scan_conflicts(evidence, now=ref_time)
        decision = self.router.route(
            context=context,
            evidence=evidence,
            now=ref_time,
            pre_detected_conflict_count=len(pre_conflicts),
        )
        instructions = self.build_register_instructions(decision, evidence, pre_conflicts, ref_time)
        return decision, instructions, pre_conflicts

    @staticmethod
    def build_register_instructions(
        decision: RoutingDecision,
        evidence: Sequence[ToolEvidence],
        pre_conflicts: Sequence[DetectedConflict],
        now: datetime,
    ) -> str:
        """Render concise, structured register & evidence constraints for model context."""
        spec = get_register_spec(decision.register_id)
        lines: List[str] = [
            f"[AGENT REGISTER POLICY: {spec.display_name} ({decision.register_id.value})]",
            f"Epistemic Posture: {spec.epistemic_posture}",
            f"Mandatory Guardrail: {spec.mandatory_guardrail}",
            "Directives:",
        ]
        for directive in spec.prompt_directives:
            lines.append(f"- {directive}")
        if decision.require_counter_hypotheses:
            lines.append(
                "- REQUIRED: Provide at least one counter-hypothesis in `counter_hypotheses`."
            )

        lines.append("\nAvailable Tool Evidence Catalog (cite exact source_id values):")
        for item in evidence:
            meta = item.metadata
            stale_note = (
                f"STALE ({meta.staleness_hours(now)}h old)" if meta.is_stale(now) else "fresh"
            )
            lines.append(
                f"- source_id={meta.source_id} | label={meta.source_label} | "
                f"authority={meta.authority_tier.value} | completeness={meta.completeness.value} | "
                f"synced_at={meta.synced_at.isoformat()} ({stale_note})"
            )

        if pre_conflicts:
            lines.append("\nDeterministically Pre-Detected Conflicts (MUST surface, do NOT hide):")
            for conflict in pre_conflicts:
                src_ids = ", ".join(s.source_id for s in conflict.conflicting_sources)
                lines.append(
                    f"- [{conflict.severity.value.upper()}] {conflict.category}: "
                    f"{conflict.summary} (sources: {src_ids})"
                )

        return "\n".join(lines)

    def validate(
        self,
        decision: RoutingDecision,
        candidate: EpistemicOutput,
        evidence: Sequence[ToolEvidence],
        now: Optional[datetime] = None,
        merge_injected: bool = True,
    ) -> tuple[EpistemicOutput, ValidationReport]:
        """Run all deterministic post-inference validators and optionally merge injected findings."""
        ref_time = now if now is not None else datetime.now(timezone.utc)
        all_issues: List[ValidationIssue] = []
        injected_conflicts = []
        injected_gaps = []

        for validator in self.validators:
            result = validator.validate(
                decision=decision,
                output=candidate,
                evidence=evidence,
                now=ref_time,
            )
            all_issues.extend(result.issues)
            injected_conflicts.extend(result.injected_conflicts)
            injected_gaps.extend(result.injected_data_gaps)

        # Counter-hypothesis check when mandated by policy
        if decision.require_counter_hypotheses and len(candidate.counter_hypotheses) == 0:
            all_issues.append(
                ValidationIssue(
                    code="MISSING_COUNTER_HYPOTHESIS",
                    severity="error",
                    validator="enforcer:policy",
                    message=(
                        f"Register '{decision.register_id.value}' requires at least one "
                        "counter-hypothesis for this workflow."
                    ),
                    field_path="counter_hypotheses",
                )
            )

        # Register alignment check
        if candidate.register_id != decision.register_id:
            all_issues.append(
                ValidationIssue(
                    code="REGISTER_MISMATCH",
                    severity="warning",
                    validator="enforcer:policy",
                    message=(
                        f"Candidate register '{candidate.register_id.value}' differs from "
                        f"routed register '{decision.register_id.value}'."
                    ),
                    field_path="register_id",
                )
            )

        merged_output = candidate.model_copy(deep=True)
        merged_output.register_id = decision.register_id

        if merge_injected:
            existing_conflict_ids = {c.conflict_id for c in merged_output.conflicts}
            for conflict in injected_conflicts:
                if conflict.conflict_id not in existing_conflict_ids:
                    merged_output.conflicts.append(conflict)
                    existing_conflict_ids.add(conflict.conflict_id)

            existing_gap_keys = {(g.source_id, g.reason) for g in merged_output.data_gaps}
            for gap in injected_gaps:
                key = (gap.source_id, gap.reason)
                if key not in existing_gap_keys:
                    merged_output.data_gaps.append(gap)
                    existing_gap_keys.add(key)

        passed = not any(issue.severity == "error" for issue in all_issues)
        report = ValidationReport(
            passed=passed,
            issues=all_issues,
            injected_conflicts=injected_conflicts,
            injected_data_gaps=injected_gaps,
        )
        return merged_output, report

    def enforce(
        self,
        context: RoutingContext,
        evidence: Sequence[ToolEvidence],
        candidate: EpistemicOutput,
        revise_fn: Optional[
            Callable[[EpistemicOutput, ValidationReport, RoutingDecision], EpistemicOutput]
        ] = None,
        now: Optional[datetime] = None,
    ) -> EnforcerResult:
        """Full post-inference enforcement pass with optional bounded revision loop."""
        ref_time = now if now is not None else datetime.now(timezone.utc)
        decision, _, _ = self.prepare(context=context, evidence=evidence, now=ref_time)

        current = candidate
        retries = 0
        validated_output, report = self.validate(
            decision=decision,
            candidate=current,
            evidence=evidence,
            now=ref_time,
            merge_injected=True,
        )

        while not report.passed and revise_fn is not None and retries < self.max_revisions:
            retries += 1
            current = revise_fn(validated_output, report, decision)
            validated_output, report = self.validate(
                decision=decision,
                candidate=current,
                evidence=evidence,
                now=ref_time,
                merge_injected=True,
            )

        affordance = compile_ui_affordance(
            decision=decision,
            output=validated_output,
            validation_report=report,
            evidence=evidence,
        )
        audit_event = build_audit_event(
            context=context,
            decision=decision,
            affordance=affordance,
            evidence=evidence,
            retry_count=retries,
            timestamp=ref_time,
        )
        if self.audit_logger is not None:
            self.audit_logger.record(audit_event)

        return EnforcerResult(
            decision=decision,
            output=validated_output,
            validation_report=report,
            affordance=affordance,
            audit_event=audit_event,
            retry_count=retries,
        )
