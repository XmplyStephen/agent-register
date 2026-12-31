"""Unit and property-based tests for core epistemic models, policy routing, and affordances."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from agent_register.core.affordances import compile_ui_affordance
from agent_register.core.models import (
    AudienceRole,
    AuthorityTier,
    CompletenessStatus,
    ConflictSeverity,
    DetectedConflict,
    DisplayMode,
    EpistemicOutput,
    EvidenceAmbiguity,
    RegisterId,
    RoutingContext,
    SourceMetadata,
    StakesLevel,
    ToolEvidence,
    ValidationReport,
)
from agent_register.core.policy import ContextRouter, infer_evidence_ambiguity


def _fresh_evidence(now: datetime, source_id: str = "src_1") -> ToolEvidence:
    return ToolEvidence(
        metadata=SourceMetadata(
            source_id=source_id,
            tool_name="ehr_lookup",
            source_label="EHR Record",
            synced_at=now - timedelta(hours=1),
            ttl_seconds=86400,
            authority_tier=AuthorityTier.SYSTEM_OF_RECORD,
            completeness=CompletenessStatus.COMPLETE,
        ),
        payload={"ok": True},
    )


def test_source_metadata_staleness_and_timezone_normalization() -> None:
    naive_sync = datetime(2026, 11, 24, 14, 0)
    now_utc = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    meta = SourceMetadata(
        source_id="rx_1",
        tool_name="pharmacy_feed",
        source_label="Retail Pharmacy",
        synced_at=naive_sync,
        ttl_seconds=43200,  # 12h
    )
    assert meta.synced_at.tzinfo == timezone.utc
    assert meta.is_stale(now_utc) is True
    assert meta.staleness_hours(now_utc) == 48.0


def test_infer_evidence_ambiguity_rules() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    fresh = _fresh_evidence(now)
    stale = ToolEvidence(
        metadata=SourceMetadata(
            source_id="rx_stale",
            tool_name="rx",
            source_label="Pharmacy",
            synced_at=now - timedelta(hours=48),
            ttl_seconds=3600,
        ),
        payload={},
    )
    degraded = ToolEvidence(
        metadata=SourceMetadata(
            source_id="allergy_err",
            tool_name="allergies",
            source_label="Allergy Service",
            synced_at=now,
            completeness=CompletenessStatus.FAILED,
            error_detail="Timeout",
        ),
        payload=None,
    )

    assert infer_evidence_ambiguity([fresh], now=now) == EvidenceAmbiguity.DETERMINISTIC
    assert infer_evidence_ambiguity([fresh, stale], now=now) == EvidenceAmbiguity.INCOMPLETE
    assert infer_evidence_ambiguity([fresh, degraded], now=now) == EvidenceAmbiguity.INCOMPLETE
    assert infer_evidence_ambiguity([], now=now) == EvidenceAmbiguity.INCOMPLETE
    assert (
        infer_evidence_ambiguity([fresh], now=now, pre_detected_conflict_count=1)
        == EvidenceAmbiguity.CONFLICTING
    )


def test_router_yaml_policy_loading(tmp_path: Path) -> None:
    policy_file = tmp_path / "policy.yaml"
    policy_file.write_text(
        """
schema_version: "1.0"
policy_name: "custom-clinical"
fallback_register: "careful_synthesizer"
rules:
  - rule_id: "always-sparring-high-advisory"
    stakes: ["high"]
    advisory_task: true
    target_register: "sparring_partner"
    require_provenance: true
    require_counter_hypotheses: true
    require_checkpoint_on_issue: true
    rationale: "Custom policy rule"
""",
        encoding="utf-8",
    )
    router = ContextRouter.from_yaml(policy_file)
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    decision = router.route(
        RoutingContext(
            workflow_id="m_and_a_diligence",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
            advisory_task=True,
        ),
        evidence=[_fresh_evidence(now)],
        now=now,
    )
    assert decision.register_id == RegisterId.SPARRING_PARTNER
    assert decision.matched_rule_id == "always-sparring-high-advisory"
    assert decision.require_counter_hypotheses is True


def test_clean_fast_path_avoids_alert_fatigue() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    router = ContextRouter()
    ev = [_fresh_evidence(now)]
    decision = router.route(
        RoutingContext(
            workflow_id="clean_clinical_check",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
        ),
        evidence=ev,
        now=now,
    )
    output = EpistemicOutput(
        register_id=decision.register_id,
        summary="All records agree.",
    )
    affordance = compile_ui_affordance(
        decision=decision,
        output=output,
        validation_report=ValidationReport(passed=True),
        evidence=ev,
    )
    assert affordance.epistemic_status == "concordant"
    assert affordance.display_mode == DisplayMode.FINAL
    assert affordance.conflict_banner is False
    assert affordance.checkpoint_required is False


def test_conflict_escalates_to_working_draft_and_checkpoint() -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    router = ContextRouter()
    ev = [_fresh_evidence(now)]
    decision = router.route(
        RoutingContext(
            workflow_id="high_stakes_conflict",
            stakes=StakesLevel.HIGH,
            audience_role=AudienceRole.DOMAIN_EXPERT,
        ),
        evidence=ev,
        now=now,
        pre_detected_conflict_count=1,
    )
    output = EpistemicOutput(
        register_id=decision.register_id,
        summary="Conflict detected.",
        conflicts=[
            DetectedConflict(
                conflict_id="c1",
                category="duplicate_therapeutic_class",
                severity=ConflictSeverity.CRITICAL,
                summary="Warfarin vs Apixaban conflict.",
                recommended_action="Verify active pill bottles with patient.",
            )
        ],
    )
    affordance = compile_ui_affordance(
        decision=decision,
        output=output,
        validation_report=ValidationReport(passed=True),
        evidence=ev,
    )
    assert affordance.epistemic_status == "conflict_detected"
    assert affordance.display_mode == DisplayMode.WORKING_DRAFT
    assert affordance.conflict_banner is True
    assert affordance.conflict_severity == ConflictSeverity.CRITICAL
    assert affordance.checkpoint_required is True
    assert len(affordance.checkpoints) == 1


@given(
    stakes=st.sampled_from(list(StakesLevel)),
    audience=st.sampled_from(list(AudienceRole)),
    advisory=st.booleans(),
    procedural=st.booleans(),
    conflicts=st.integers(min_value=0, max_value=3),
)
def test_property_context_router_is_deterministic_and_total(
    stakes: StakesLevel,
    audience: AudienceRole,
    advisory: bool,
    procedural: bool,
    conflicts: int,
) -> None:
    now = datetime(2026, 11, 26, 14, 0, tzinfo=timezone.utc)
    router = ContextRouter()
    ctx = RoutingContext(
        workflow_id="prop_test",
        stakes=stakes,
        audience_role=audience,
        advisory_task=advisory,
        procedural_task=procedural,
    )
    ev = [_fresh_evidence(now)]
    d1 = router.route(ctx, ev, now=now, pre_detected_conflict_count=conflicts)
    d2 = router.route(ctx, ev, now=now, pre_detected_conflict_count=conflicts)
    assert d1 == d2
    if stakes == StakesLevel.HIGH:
        assert d1.require_provenance is True
        assert d1.require_checkpoint_on_issue is True
