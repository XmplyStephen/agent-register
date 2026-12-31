"""Offline integration tests for Phase 3 adapters: OpenAI Agents SDK, Google ADK, CrewAI, Temporal."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from agent_register.adapters.crewai import CrewAISupervisorGuardrail
from agent_register.adapters.google_adk import GoogleADKEpistemicCallbacks
from agent_register.adapters.mcp import extract_tool_evidence
from agent_register.adapters.openai_agents import OpenAIAgentsGuardrail
from agent_register.adapters.temporal import CheckpointDecision, EpistemicHITLGate
from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    ReviewTelemetry,
    RoutingContext,
    StakesLevel,
    VerifiedClaim,
)
from agent_register_enterprise.validators.clinical import ClinicalMedicationConflictValidator
from examples.clinical_mcp_server.server import (
    REFERENCE_NOW,
    get_hospital_discharge_summary,
    get_outpatient_clinic_record,
    get_retail_pharmacy_fills,
)
from examples.temporal_hitl_approval.run_demo import run_hitl_demo


def _conflict_evidence() -> list:
    return [
        extract_tool_evidence(
            "get_hospital_discharge_summary", get_hospital_discharge_summary("SYNTH-68AF-001")
        ),
        extract_tool_evidence(
            "get_outpatient_clinic_record", get_outpatient_clinic_record("SYNTH-68AF-001")
        ),
        extract_tool_evidence(
            "get_retail_pharmacy_fills", get_retail_pharmacy_fills("SYNTH-68AF-001")
        ),
    ]


def _naive_warfarin_output() -> EpistemicOutput:
    return EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="Patient stable on warfarin 5mg daily.",
        verified_claims=[
            VerifiedClaim(
                claim_id="c1",
                statement="Outpatient note lists warfarin 5mg daily.",
                provenance=[
                    ProvenanceRef(
                        source_id="outpatient_note_SYNTH-68AF-001_2026_11_10",
                        source_label="Outpatient Clinic Note (Nov 10)",
                        timestamp=datetime(2026, 11, 10, 9, 15, tzinfo=timezone.utc),
                    )
                ],
            )
        ],
    )


def test_openai_agents_guardrail_triggers_tripwire_on_silent_conflict() -> None:
    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    guardrail = OpenAIAgentsGuardrail(enforcer)
    ctx = RoutingContext(
        workflow_id="openai_clinical",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )
    outcome = guardrail.evaluate(
        context=ctx,
        evidence=_conflict_evidence(),
        candidate_output=_naive_warfarin_output(),
        now=REFERENCE_NOW,
    )
    assert outcome.tripwire_triggered is True
    assert outcome.reason is not None
    assert "SILENT_CLINICAL_CONFLICT" in outcome.reason
    assert outcome.output_info.affordance.checkpoint_required is True


def test_google_adk_callbacks_capture_tools_inject_policy_and_enforce() -> None:
    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    adk = GoogleADKEpistemicCallbacks(enforcer)
    adk.after_tool_callback(
        "get_hospital_discharge_summary", get_hospital_discharge_summary("SYNTH-68AF-001")
    )
    adk.after_tool_callback(
        "get_outpatient_clinic_record", get_outpatient_clinic_record("SYNTH-68AF-001")
    )
    adk.after_tool_callback(
        "get_retail_pharmacy_fills", get_retail_pharmacy_fills("SYNTH-68AF-001")
    )

    ctx = RoutingContext(
        workflow_id="adk_clinical",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )
    prompt, decision = adk.before_model_callback(
        context=ctx,
        base_system_instruction="You are a clinical synthesis assistant.",
        now=REFERENCE_NOW,
    )
    assert decision.register_id == RegisterId.CAREFUL_SYNTHESIZER
    assert "Deterministically Pre-Detected Conflicts" in prompt
    assert "STALE (48.0h old)" in prompt

    result = adk.after_model_callback(
        context=ctx,
        candidate_output=_naive_warfarin_output().model_dump_json(),
        now=REFERENCE_NOW,
    )
    assert result.validation_report.passed is False
    assert len(result.output.conflicts) == 1
    assert len(result.output.data_gaps) == 1


@dataclass
class _FakeCrewAITaskOutput:
    raw: str
    pydantic: Optional[EpistemicOutput] = None


def test_crewai_supervisor_guardrail_blocks_bad_draft_and_passes_governed_draft() -> None:
    enforcer = EpistemicEnforcer(
        validators=[*default_generic_validators(), ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    evidence = _conflict_evidence()
    ctx = RoutingContext(
        workflow_id="crewai_supervisor",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )
    guardrail = CrewAISupervisorGuardrail(
        enforcer=enforcer,
        context=ctx,
        evidence_provider=lambda: evidence,
        now_provider=lambda: REFERENCE_NOW,
    )

    ok_bad, feedback = guardrail(
        _FakeCrewAITaskOutput(raw=_naive_warfarin_output().model_dump_json())
    )
    assert ok_bad is False
    assert "SILENT_CLINICAL_CONFLICT" in feedback
    assert "UNDISCLOSED_STALE_FEED" in feedback

    # Now supply the properly surfaced output (conflicts + stale gap included)
    assert guardrail.last_result is not None
    fixed_output = guardrail.last_result.output
    ok_good, payload = guardrail(_FakeCrewAITaskOutput(raw=fixed_output.model_dump_json()))
    assert ok_good is True
    assert payload["epistemic_status"] == "conflict_detected"
    assert payload["checkpoint_required"] is True


def test_temporal_hitl_demo_and_rubber_stamp_detection() -> None:
    async def _run() -> None:
        approved_conflict, audit_conflict = await run_hitl_demo("SYNTH-68AF-001")
        assert approved_conflict is True
        assert audit_conflict.checkpoint_required is True
        assert audit_conflict.review_telemetry is not None
        assert audit_conflict.review_telemetry.suspected_rubber_stamp is False

        approved_clean, audit_clean = await run_hitl_demo("SYNTH-CLEAN-002")
        assert approved_clean is True
        assert audit_clean.checkpoint_required is False
        assert audit_clean.review_telemetry is None

        # Verify rapid click-through (<2000ms) sets suspected_rubber_stamp=True
        gate = EpistemicHITLGate(rubber_stamp_threshold_ms=2000)
        gate.submit_signal(
            CheckpointDecision(
                approved=True,
                confirmed_checkpoint_ids=["chk_1"],
                review_telemetry=ReviewTelemetry(review_duration_ms=450),
            )
        )
        assert gate.is_resolved is True
        assert gate._decision is not None
        assert gate._decision.review_telemetry.suspected_rubber_stamp is True

    asyncio.run(_run())
