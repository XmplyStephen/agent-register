"""Unit tests for generic deterministic validators and the pluggable clinical conflict pack."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agent_register.core.enforcer import EpistemicEnforcer, default_generic_validators
from agent_register.core.models import (
    AudienceRole,
    AuthorityTier,
    CompletenessStatus,
    ConflictSeverity,
    EpistemicOutput,
    ProvenanceRef,
    RegisterId,
    RoutingContext,
    SourceMetadata,
    StakesLevel,
    ToolEvidence,
    VerifiedClaim,
)
from agent_register_enterprise.validators.clinical import ClinicalMedicationConflictValidator


def test_provenance_validator_blocks_unanchored_and_spoofed_source_ids() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    ev = [
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="real_source_1",
                tool_name="ehr",
                source_label="EHR",
                synced_at=now,
            ),
            payload={"medications": []},
        )
    ]
    bad_output = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="Patient stable.",
        verified_claims=[
            VerifiedClaim(claim_id="c1", statement="Unanchored claim.", provenance=[]),
            VerifiedClaim(
                claim_id="c2",
                statement="Spoofed citation.",
                provenance=[
                    ProvenanceRef(
                        source_id="fabricated_source_999",
                        source_label="Fake Note",
                        timestamp=now,
                    )
                ],
            ),
        ],
    )
    enforcer = EpistemicEnforcer(validators=default_generic_validators(), max_revisions=0)
    res = enforcer.enforce(
        context=RoutingContext(
            workflow_id="prov_test",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
        ),
        evidence=ev,
        candidate=bad_output,
        now=now,
    )
    codes = {i.code for i in res.validation_report.issues}
    assert res.validation_report.passed is False
    assert "UNANCHORED_CLAIM" in codes
    assert "UNKNOWN_SOURCE_ID" in codes
    assert res.audit_event.unanchored_claim_count == 2


def test_staleness_and_completeness_validators_inject_missing_gaps() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    ev = [
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="rx_stale",
                tool_name="rx",
                source_label="Retail Pharmacy",
                synced_at=now - timedelta(hours=48),
                ttl_seconds=43200,
            ),
            payload={},
        ),
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="allergy_failed",
                tool_name="allergies",
                source_label="Allergy Service",
                synced_at=now,
                completeness=CompletenessStatus.FAILED,
                error_detail="504 Gateway Timeout",
            ),
            payload=None,
        ),
    ]
    silent_output = EpistemicOutput(
        register_id=RegisterId.CAREFUL_SYNTHESIZER,
        summary="No issues found.",
    )
    enforcer = EpistemicEnforcer(validators=default_generic_validators(), max_revisions=0)
    res = enforcer.enforce(
        context=RoutingContext(
            workflow_id="gap_test",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
        ),
        evidence=ev,
        candidate=silent_output,
        now=now,
    )
    codes = {i.code for i in res.validation_report.issues}
    assert res.validation_report.passed is False
    assert "UNDISCLOSED_STALE_FEED" in codes
    assert "UNDISCLOSED_INCOMPLETE_SOURCE" in codes
    assert len(res.output.data_gaps) == 2
    assert res.affordance.epistemic_status == "degraded_evidence"
    assert res.affordance.checkpoint_required is True


def test_clinical_validator_catches_warfarin_apixaban_and_allergy_conflicts() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    ev = [
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="hosp_1",
                tool_name="discharge",
                source_label="Hospital Discharge",
                synced_at=now,
                authority_tier=AuthorityTier.CLINICAL_NOTE,
            ),
            payload={
                "medications": [
                    {"name": "apixaban", "dose": "5mg BID", "status": "new_start"},
                    {"name": "amoxicillin", "dose": "500mg TID", "status": "new_start"},
                ]
            },
        ),
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="clinic_1",
                tool_name="clinic",
                source_label="Outpatient Clinic",
                synced_at=now,
                authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
            ),
            payload={
                "medications": [{"name": "warfarin", "dose": "5mg daily", "status": "active"}],
                "allergies": [{"substance": "penicillin", "reaction": "anaphylaxis"}],
            },
        ),
    ]
    validator = ClinicalMedicationConflictValidator()
    pre = validator.pre_scan_conflicts(ev, now=now)
    categories = {c.category for c in pre}
    assert "duplicate_therapeutic_class" in categories
    assert "allergy_contraindication" in categories
    assert all(c.severity == ConflictSeverity.CRITICAL for c in pre)


def test_clinical_validator_zero_false_positives_on_clean_concordant_records() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    ev = [
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="hosp_clean",
                tool_name="discharge",
                source_label="Hospital Discharge",
                synced_at=now,
                ttl_seconds=86400,
            ),
            payload={
                "medications": [
                    {"name": "atorvastatin", "dose": "40mg daily", "status": "continued"},
                    {"name": "metformin", "dose": "500mg BID", "status": "continued"},
                ]
            },
        ),
        ToolEvidence(
            metadata=SourceMetadata(
                source_id="clinic_clean",
                tool_name="clinic",
                source_label="Outpatient Clinic",
                synced_at=now,
                ttl_seconds=86400,
            ),
            payload={
                "medications": [
                    {"name": "atorvastatin", "dose": "40mg daily", "status": "active"},
                    {"name": "metformin", "dose": "500mg BID", "status": "active"},
                ]
            },
        ),
    ]
    validator = ClinicalMedicationConflictValidator()
    assert validator.pre_scan_conflicts(ev, now=now) == []
