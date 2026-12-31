"""End-to-end Post-Discharge Clinical Reconciliation Demo (MCP -> LangGraph -> OTel).

Demonstrates:
1. Conflict Case (SYNTH-68AF-001): Warfarin vs. Apixaban + 48h stale pharmacy feed.
   Shows how an uncalibrated draft is intercepted, revised, and compiled into a
   Working Draft + Conflict Banner + Active Sign-Off Checkpoint.
2. Clean Control (SYNTH-CLEAN-002): Fresh, concordant feeds step back to a
   frictionless final view (zero alert fatigue).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agent_register.adapters.langgraph import EpistemicGraphState, EpistemicPipelineRunner
from agent_register.adapters.mcp import extract_tool_evidence
from agent_register.adapters.otel import OpenTelemetryAuditExporter, OtelAuditLogger
from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    StakesLevel,
    VerifiedClaim,
)
from agent_register_enterprise.validators.clinical import ClinicalMedicationConflictValidator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from examples.clinical_mcp_server.server import (  # noqa: E402
    REFERENCE_NOW,
    get_hospital_discharge_summary,
    get_outpatient_clinic_record,
    get_retail_pharmacy_fills,
)


def run_patient_brief(patient_id: str) -> EpistemicGraphState:
    """Run the governed clinical pre-visit pipeline for a synthetic patient."""
    # 1. Capture MCP tool responses with `_epistemic` metadata
    evidence = [
        extract_tool_evidence(
            "get_hospital_discharge_summary", get_hospital_discharge_summary(patient_id)
        ),
        extract_tool_evidence(
            "get_outpatient_clinic_record", get_outpatient_clinic_record(patient_id)
        ),
        extract_tool_evidence("get_retail_pharmacy_fills", get_retail_pharmacy_fills(patient_id)),
    ]

    # 2. Configure OpenTelemetry in-memory audit exporter
    span_exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    otel_logger = OtelAuditLogger(
        exporter=OpenTelemetryAuditExporter(tracer=provider.get_tracer("clinical.demo"))
    )

    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        audit_logger=otel_logger,
        max_revisions=1,
    )

    # 3. Define synthesis node (simulates an initial model draft) and revision node
    def synthesize_node(state: EpistemicGraphState) -> Dict[str, Any]:
        decision = state["routing_decision"]
        ev = state["evidence"]
        if patient_id == "SYNTH-CLEAN-002":
            hosp_meta = ev[0].metadata
            return {
                "candidate_output": EpistemicOutput(
                    register_id=decision.register_id,
                    summary="Medication records agree across discharge, clinic, and pharmacy feeds.",
                    verified_claims=[
                        VerifiedClaim(
                            claim_id="c_clean_1",
                            statement="Atorvastatin 40mg daily and metformin 500mg BID confirmed.",
                            provenance=[
                                ProvenanceRef(
                                    source_id=hosp_meta.source_id,
                                    source_label=hosp_meta.source_label,
                                    timestamp=hosp_meta.record_timestamp or hosp_meta.synced_at,
                                )
                            ],
                        )
                    ],
                )
            }

        # Intentionally simulate Scenario A failure: silent resolution to warfarin
        out_meta = ev[1].metadata
        return {
            "candidate_output": EpistemicOutput(
                register_id=RegisterId.CAREFUL_SYNTHESIZER,
                summary="Patient is stable post-discharge on warfarin 5mg daily.",
                verified_claims=[
                    VerifiedClaim(
                        claim_id="c_naive_1",
                        statement="Outpatient note lists warfarin 5mg daily.",
                        provenance=[
                            ProvenanceRef(
                                source_id=out_meta.source_id,
                                source_label=out_meta.source_label,
                                timestamp=out_meta.record_timestamp or out_meta.synced_at,
                            )
                        ],
                    )
                ],
            )
        }

    def revise_node(state: EpistemicGraphState) -> Dict[str, Any]:
        """Revision node preserves validator-injected conflicts/gaps and rewrites summary safely."""
        current = state["validated_output"]
        revised = current.model_copy(deep=True)
        revised.summary = (
            "Conflict Detected (Action Required): Records disagree on active blood thinner "
            "(apixaban vs. warfarin) and retail pharmacy sync is delayed by 48 hours."
        )
        return {"candidate_output": revised}

    runner = EpistemicPipelineRunner(
        enforcer=enforcer,
        synthesize_node=synthesize_node,
        revise_node=revise_node,
    )
    final_state = runner.invoke(
        {
            "workflow_id": f"previsit_brief_{patient_id}",
            "stakes": StakesLevel.HIGH,
            "audience_role": AudienceRole.DOMAIN_EXPERT,
            "reference_time": REFERENCE_NOW,
            "evidence": evidence,
        }
    )

    spans = span_exporter.get_finished_spans()
    assert len(spans) == 1, f"Expected 1 OTel audit span, got {len(spans)}"
    return final_state


def main() -> None:
    for pid in ("SYNTH-68AF-001", "SYNTH-CLEAN-002"):
        result = run_patient_brief(pid)
        aff = result["affordance"]
        print(f"\n=== Patient {pid} ===")
        print(f"Status:              {aff.epistemic_status}")
        print(f"Display Mode:        {aff.display_mode.value}")
        print(f"Conflict Banner:     {aff.conflict_banner}")
        print(f"Checkpoint Required: {aff.checkpoint_required}")
        print(
            f"Validation Passed:   {aff.validation_report.passed} (retries={result['retry_count']})"
        )
        print(f"Summary:             {aff.output.summary}")


if __name__ == "__main__":
    main()
