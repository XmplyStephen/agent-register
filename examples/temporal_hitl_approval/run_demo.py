"""Durable HITL Epistemic Checkpoint Demo (Temporal-compatible activity + signal gate)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Tuple

from agent_register.adapters.mcp import extract_tool_evidence
from agent_register.adapters.temporal import (
    CheckpointDecision,
    EpistemicActivityInput,
    EpistemicActivityOutput,
    EpistemicHITLGate,
    EpistemicVerificationActivity,
)
from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    EpistemicAuditEvent,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    ReviewTelemetry,
    RoutingContext,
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


async def run_hitl_demo(patient_id: str) -> Tuple[bool, EpistemicAuditEvent]:
    """Execute durable epistemic verification and pause for clinician sign-off when needed."""
    evidence = [
        extract_tool_evidence(
            "get_hospital_discharge_summary", get_hospital_discharge_summary(patient_id)
        ),
        extract_tool_evidence(
            "get_outpatient_clinic_record", get_outpatient_clinic_record(patient_id)
        ),
        extract_tool_evidence("get_retail_pharmacy_fills", get_retail_pharmacy_fills(patient_id)),
    ]
    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    activity = EpistemicVerificationActivity(enforcer)
    ctx = RoutingContext(
        workflow_id=f"temporal_hitl_{patient_id}",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )

    first_meta = evidence[0].metadata
    candidate = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary=f"Pre-visit brief generated for {patient_id}.",
        verified_claims=[
            VerifiedClaim(
                claim_id="c1",
                statement="Medication list retrieved from clinical records.",
                provenance=[
                    ProvenanceRef(
                        source_id=first_meta.source_id,
                        source_label=first_meta.source_label,
                        timestamp=first_meta.record_timestamp or first_meta.synced_at,
                    )
                ],
            )
        ],
    )

    raw_result = await activity.verify_epistemic_output(
        EpistemicActivityInput(
            context=ctx,
            evidence=evidence,
            candidate_output=candidate,
            reference_time=REFERENCE_NOW,
        ).model_dump(mode="json")
    )
    act_out = EpistemicActivityOutput.model_validate(raw_result)
    gate = EpistemicHITLGate(rubber_stamp_threshold_ms=2000)

    async def _simulate_clinician_review() -> None:
        await asyncio.sleep(0.02)
        gate.submit_signal(
            CheckpointDecision(
                approved=True,
                confirmed_checkpoint_ids=[c.checkpoint_id for c in act_out.affordance.checkpoints],
                review_telemetry=ReviewTelemetry(
                    review_duration_ms=4200,
                    assumptions_edited=1,
                    checkpoints_confirmed=[c.checkpoint_id for c in act_out.affordance.checkpoints],
                    override_applied=True,
                    reviewer_role=AudienceRole.DOMAIN_EXPERT,
                ),
                reviewer_notes="Confirmed patient is taking apixaban; instructed to stop warfarin.",
            )
        )

    if act_out.requires_hitl_pause:
        asyncio.create_task(_simulate_clinician_review())

    approved, _, final_audit = await gate.wait_for_checkpoint(
        context=ctx,
        evidence=evidence,
        affordance=act_out.affordance,
        timeout_seconds=2.0,
    )
    return approved, final_audit


async def _main() -> None:
    for pid in ("SYNTH-68AF-001", "SYNTH-CLEAN-002"):
        approved, audit = await run_hitl_demo(pid)
        print(
            f"{pid}: approved={approved} | checkpoint_required={audit.checkpoint_required} | "
            f"status={audit.epistemic_status} | review={audit.review_telemetry}"
        )


if __name__ == "__main__":
    asyncio.run(_main())
