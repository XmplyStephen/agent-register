"""Unit tests for the Open-Core plugin boundary and enterprise control-plane components."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

import pytest

from agent_register.core.models import (
    AudienceRole,
    AuthorityTier,
    EpistemicAuditEvent,
    EpistemicOutput,
    EvidenceAmbiguity,
    ProvenanceRef,
    RegisterId,
    ReviewTelemetry,
    RoutingContext,
    RoutingDecision,
    SourceMetadata,
    StakesLevel,
    ToolEvidence,
    VerifiedClaim,
)
from agent_register.validators import discover_validator_packs, load_validator_pack
from agent_register_enterprise.control_plane import (
    PreScanGovernancePipeline,
    RubberStampMonitor,
)
from agent_register_enterprise.validators.clinical import ClinicalMedicationConflictValidator


def test_entry_point_plugin_discovery_and_loader() -> None:
    packs = discover_validator_packs()
    assert "clinical" in packs
    validator = load_validator_pack("clinical")
    assert isinstance(validator, ClinicalMedicationConflictValidator)

    with pytest.raises(LookupError, match="not installed"):
        load_validator_pack("nonexistent_pack")


def test_prescan_governance_pipeline_catches_silent_conflict() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    evidence = [
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="hosp_discharge_1",
                tool_name="get_discharge",
                source_label="Hospital Discharge",
                synced_at=now,
                record_timestamp=now,
                ttl_seconds=86400,
                authority_tier=AuthorityTier.CLINICAL_NOTE,
            ),
            payload={"medications": [{"name": "apixaban", "dose": "5mg bid", "status": "active"}]},
        ),
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="outpatient_1",
                tool_name="get_outpatient",
                source_label="Outpatient EHR",
                synced_at=now,
                record_timestamp=now,
                ttl_seconds=86400,
                authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
            ),
            payload={
                "medications": [{"name": "warfarin", "dose": "5mg daily", "status": "active"}]
            },
        ),
    ]

    captured_instructions: list[str] = []

    def fake_model(
        decision: RoutingDecision,
        instructions: str,
        ev: Sequence[ToolEvidence],
    ) -> EpistemicOutput:
        captured_instructions.append(instructions)
        return EpistemicOutput(
            register_id=decision.register_id,
            summary="Patient appears stable on warfarin.",
            verified_claims=[
                VerifiedClaim(
                    claim_id="c1",
                    statement="Outpatient EHR lists warfarin.",
                    provenance=[
                        ProvenanceRef(
                            source_id="outpatient_1",
                            source_label="Outpatient EHR",
                            timestamp=now,
                        )
                    ],
                )
            ],
        )

    pipeline = PreScanGovernancePipeline(
        domain_validators=[ClinicalMedicationConflictValidator()],
        max_revisions=0,
    )
    ctx = RoutingContext(
        workflow_id="previsit_brief",
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
    )
    run = pipeline.execute(context=ctx, evidence=evidence, generate_fn=fake_model, now=now)

    assert len(run.pre_scanned_conflicts) == 1
    assert "Deterministically Pre-Detected Conflicts" in captured_instructions[0]
    assert run.post_inference_catches == 1
    assert run.enforcer_result.affordance.conflict_banner is True
    assert run.enforcer_result.affordance.checkpoint_required is True
    assert run.pre_scan_ms >= 0.0


def _make_audit_event(
    idx: int,
    workflow_id: str,
    duration_ms: int,
    edited: int = 0,
    rubber_stamp: bool = False,
) -> EpistemicAuditEvent:
    return EpistemicAuditEvent(
        event_id=f"evt-{idx}",
        timestamp=datetime(2026, 11, 26, 14, idx, tzinfo=timezone.utc),
        workflow_id=workflow_id,
        stakes=StakesLevel.HIGH,
        audience_role=AudienceRole.DOMAIN_EXPERT,
        ambiguity=EvidenceAmbiguity.CONFLICTING,
        selected_register=RegisterId.CAREFUL_SYNTHESIZER,
        epistemic_status="conflict_detected",
        validation_passed=True,
        checkpoint_required=True,
        review_telemetry=ReviewTelemetry(
            review_duration_ms=duration_ms,
            assumptions_edited=edited,
            checkpoints_confirmed=["chk-1"],
            suspected_rubber_stamp=rubber_stamp,
        ),
    )


def test_rubber_stamp_monitor_escalates_on_checkbox_fatigue() -> None:
    monitor = RubberStampMonitor(
        warning_rate=0.25,
        critical_rate=0.50,
        min_samples=5,
        base_dwell_ms=2000,
    )

    # Healthy workflow
    for i in range(6):
        monitor.ingest_event(_make_audit_event(i, "wf_healthy", duration_ms=5200, edited=1))
    rec_ok = monitor.recommend("wf_healthy")
    assert rec_ok.action == "none"
    assert rec_ok.rubber_stamp_rate == 0.0

    # Warning-level checkbox fatigue (2/6 = 33%, 0 edits)
    for i in range(6):
        fast = i < 2
        monitor.ingest_event(
            _make_audit_event(
                i,
                "wf_warning",
                duration_ms=800 if fast else 3500,
                edited=0,
                rubber_stamp=fast,
            )
        )
    rec_warn = monitor.recommend("wf_warning")
    assert rec_warn.action == "require_assumption_edit_or_note"
    assert rec_warn.recommended_min_dwell_ms == 3000

    # Critical checkbox fatigue (4/6 = 67%)
    for i in range(6):
        fast = i < 4
        monitor.ingest_event(
            _make_audit_event(
                i,
                "wf_critical",
                duration_ms=600 if fast else 3000,
                edited=0,
                rubber_stamp=fast,
            )
        )
    rec_crit = monitor.recommend("wf_critical")
    assert rec_crit.action == "require_secondary_signoff"
    assert rec_crit.recommended_min_dwell_ms == 4000
