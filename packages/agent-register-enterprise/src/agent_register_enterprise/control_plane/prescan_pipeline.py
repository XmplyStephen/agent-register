"""Pre-Inference Deterministic Epistemic Pre-Scan & Hybrid Governance Pipeline (Apache-2.0).

Orchestrates the closed-loop runtime governance sequence:
1. Sub-millisecond deterministic pre-inference cross-source conflict pre-scanning.
2. Dynamic Context Router conditioning and structured prompt/catalog injection.
3. Foundation-model structured synthesis via a caller-supplied generation callback.
4. Deterministic post-inference validation, patching, and bounded revision (max 1 retry).
5. Instrumentation of pre-scan timing, synthesis latency, and post-inference catch counts.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, List, Optional, Sequence

from agent_register.core.enforcer import (
    EnforcerResult,
    EpistemicEnforcer,
    default_generic_validators,
)
from agent_register.core.models import (
    DetectedConflict,
    EpistemicOutput,
    RoutingContext,
    RoutingDecision,
    ToolEvidence,
    ValidationReport,
)
from agent_register.core.policy import ContextRouter
from agent_register.core.telemetry import AuditLogger
from agent_register.validators.base import BaseValidator

GenerateFn = Callable[[RoutingDecision, str, Sequence[ToolEvidence]], EpistemicOutput]
ReviseFn = Callable[[EpistemicOutput, ValidationReport, RoutingDecision], EpistemicOutput]


@dataclass(frozen=True)
class PreScanRunResult:
    """Structured execution result and timing breakdown for PreScanGovernancePipeline."""

    enforcer_result: EnforcerResult
    pre_scanned_conflicts: List[DetectedConflict]
    pre_scan_ms: float
    synthesis_ms: float
    post_enforce_ms: float
    post_inference_catches: int


class PreScanGovernancePipeline:
    """Enterprise pre-scan and post-inference epistemic governance runner."""

    def __init__(
        self,
        domain_validators: Optional[Sequence[BaseValidator]] = None,
        router: Optional[ContextRouter] = None,
        audit_logger: Optional[AuditLogger] = None,
        max_revisions: int = 1,
    ) -> None:
        validators: List[BaseValidator] = list(default_generic_validators())
        if domain_validators:
            validators.extend(domain_validators)
        self.enforcer = EpistemicEnforcer(
            router=router,
            validators=validators,
            audit_logger=audit_logger,
            max_revisions=max_revisions,
        )

    def execute(
        self,
        context: RoutingContext,
        evidence: Sequence[ToolEvidence],
        generate_fn: GenerateFn,
        revise_fn: Optional[ReviseFn] = None,
        now: Optional[datetime] = None,
    ) -> PreScanRunResult:
        """Run pre-inference scan, conditioned synthesis, and post-inference enforcement."""
        ref_time = now if now is not None else datetime.now(timezone.utc)

        t0 = time.perf_counter()
        decision, instructions, pre_conflicts = self.enforcer.prepare(
            context=context,
            evidence=evidence,
            now=ref_time,
        )
        pre_scan_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        candidate = generate_fn(decision, instructions, evidence)
        synthesis_ms = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        enforcer_result = self.enforcer.enforce(
            context=context,
            evidence=evidence,
            candidate=candidate,
            revise_fn=revise_fn,
            now=ref_time,
        )
        post_enforce_ms = (time.perf_counter() - t2) * 1000.0

        catches = len(enforcer_result.validation_report.injected_conflicts) + len(
            enforcer_result.validation_report.injected_data_gaps
        )
        return PreScanRunResult(
            enforcer_result=enforcer_result,
            pre_scanned_conflicts=pre_conflicts,
            pre_scan_ms=round(pre_scan_ms, 3),
            synthesis_ms=round(synthesis_ms, 3),
            post_enforce_ms=round(post_enforce_ms, 3),
            post_inference_catches=catches,
        )
