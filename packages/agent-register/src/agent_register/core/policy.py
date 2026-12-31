"""Deterministic Context Router and YAML policy engine."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional

import yaml

from agent_register.core.models import (
    AudienceRole,
    CompletenessStatus,
    EvidenceAmbiguity,
    RegisterId,
    RegisterPolicyRule,
    RegisterPolicySet,
    RoutingContext,
    RoutingDecision,
    StakesLevel,
    ToolEvidence,
)


def default_policy_set() -> RegisterPolicySet:
    """Return the standard enterprise routing policy set."""
    return RegisterPolicySet(
        policy_name="default-enterprise-policy",
        rules=[
            RegisterPolicyRule(
                rule_id="high-stakes-advisory-sparring",
                stakes=[StakesLevel.HIGH],
                advisory_task=True,
                target_register=RegisterId.SPARRING_PARTNER,
                require_provenance=True,
                require_counter_hypotheses=True,
                require_checkpoint_on_issue=True,
                rationale="High-stakes advisory tasks require exploratory framing and counter-hypotheses.",
            ),
            RegisterPolicyRule(
                rule_id="high-stakes-conflicting-or-incomplete",
                stakes=[StakesLevel.HIGH],
                ambiguities=[EvidenceAmbiguity.CONFLICTING, EvidenceAmbiguity.INCOMPLETE],
                target_register=RegisterId.CAREFUL_SYNTHESIZER,
                require_provenance=True,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=True,
                rationale="High-stakes workflows with conflicting or stale/incomplete evidence require Careful Synthesizer and active checkpoints.",
            ),
            RegisterPolicyRule(
                rule_id="high-stakes-early-career-review",
                stakes=[StakesLevel.HIGH],
                audience_roles=[AudienceRole.EARLY_CAREER],
                target_register=RegisterId.CAREFUL_SYNTHESIZER,
                require_provenance=True,
                require_counter_hypotheses=True,
                require_checkpoint_on_issue=True,
                rationale="High-stakes outputs for early-career staff preserve source transparency and counter-hypotheses to protect judgment development.",
            ),
            RegisterPolicyRule(
                rule_id="high-stakes-deterministic-expert",
                stakes=[StakesLevel.HIGH],
                ambiguities=[EvidenceAmbiguity.DETERMINISTIC],
                target_register=RegisterId.CAREFUL_SYNTHESIZER,
                require_provenance=True,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=True,
                rationale="High-stakes deterministic workflows still retain provenance links while enabling clean fast-path UI when concordant.",
            ),
            RegisterPolicyRule(
                rule_id="external-customer-concierge",
                audience_roles=[AudienceRole.EXTERNAL_CUSTOMER],
                target_register=RegisterId.STEADY_CONCIERGE,
                require_provenance=False,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=False,
                rationale="External customer interactions use Steady Concierge for clear, plain-language escalation.",
            ),
            RegisterPolicyRule(
                rule_id="low-stakes-procedural-operator",
                stakes=[StakesLevel.LOW],
                ambiguities=[EvidenceAmbiguity.DETERMINISTIC],
                procedural_task=True,
                target_register=RegisterId.CRISP_OPERATOR,
                require_provenance=False,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=False,
                rationale="Low-stakes deterministic procedural tasks use frictionless Crisp Operator.",
            ),
            RegisterPolicyRule(
                rule_id="medium-stakes-advisory-sparring",
                stakes=[StakesLevel.MEDIUM],
                advisory_task=True,
                target_register=RegisterId.SPARRING_PARTNER,
                require_provenance=True,
                require_counter_hypotheses=True,
                require_checkpoint_on_issue=False,
                rationale="Medium-stakes strategic drafts benefit from Sparring Partner framing.",
            ),
            RegisterPolicyRule(
                rule_id="medium-stakes-default-synthesizer",
                stakes=[StakesLevel.MEDIUM],
                target_register=RegisterId.CAREFUL_SYNTHESIZER,
                require_provenance=True,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=False,
                rationale="Medium-stakes internal synthesis defaults to Careful Synthesizer with provenance links.",
            ),
            RegisterPolicyRule(
                rule_id="low-stakes-default-operator",
                stakes=[StakesLevel.LOW],
                ambiguities=[EvidenceAmbiguity.DETERMINISTIC],
                target_register=RegisterId.CRISP_OPERATOR,
                require_provenance=False,
                require_counter_hypotheses=False,
                require_checkpoint_on_issue=False,
                rationale="Low-stakes deterministic tasks default to Crisp Operator.",
            ),
        ],
        fallback_register=RegisterId.CAREFUL_SYNTHESIZER,
    )


def infer_evidence_ambiguity(
    evidence: Iterable[ToolEvidence],
    now: Optional[datetime] = None,
    pre_detected_conflict_count: int = 0,
) -> EvidenceAmbiguity:
    """Deterministically infer evidence ambiguity from tool metadata and pre-checks."""
    ref_time = now if now is not None else datetime.now(timezone.utc)
    items: List[ToolEvidence] = list(evidence)

    if pre_detected_conflict_count > 0:
        return EvidenceAmbiguity.CONFLICTING

    if not items:
        return EvidenceAmbiguity.INCOMPLETE

    for item in items:
        meta = item.metadata
        if meta.completeness != CompletenessStatus.COMPLETE:
            return EvidenceAmbiguity.INCOMPLETE
        if meta.is_stale(ref_time):
            return EvidenceAmbiguity.INCOMPLETE

    return EvidenceAmbiguity.DETERMINISTIC


class ContextRouter:
    """Evaluates workflow context and tool metadata to select an epistemic register."""

    def __init__(self, policy_set: Optional[RegisterPolicySet] = None) -> None:
        self.policy_set = policy_set if policy_set is not None else default_policy_set()

    @classmethod
    def from_yaml(cls, path: Path) -> ContextRouter:
        """Load routing rules from a validated YAML policy file."""
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        policy_set = RegisterPolicySet.model_validate(raw)
        return cls(policy_set=policy_set)

    @staticmethod
    def _rule_matches(
        rule: RegisterPolicyRule,
        context: RoutingContext,
        ambiguity: EvidenceAmbiguity,
    ) -> bool:
        if rule.stakes is not None and context.stakes not in rule.stakes:
            return False
        if rule.audience_roles is not None and context.audience_role not in rule.audience_roles:
            return False
        if rule.ambiguities is not None and ambiguity not in rule.ambiguities:
            return False
        if rule.advisory_task is not None and context.advisory_task != rule.advisory_task:
            return False
        return not (
            rule.procedural_task is not None and context.procedural_task != rule.procedural_task
        )

    def route(
        self,
        context: RoutingContext,
        evidence: Iterable[ToolEvidence],
        now: Optional[datetime] = None,
        pre_detected_conflict_count: int = 0,
    ) -> RoutingDecision:
        """Deterministically assign a register and guardrail requirements."""
        ambiguity = (
            context.explicit_ambiguity
            if context.explicit_ambiguity is not None
            else infer_evidence_ambiguity(
                evidence,
                now=now,
                pre_detected_conflict_count=pre_detected_conflict_count,
            )
        )
        clean_fast_path = (
            ambiguity == EvidenceAmbiguity.DETERMINISTIC and pre_detected_conflict_count == 0
        )

        for rule in self.policy_set.rules:
            if self._rule_matches(rule, context, ambiguity):
                return RoutingDecision(
                    register_id=rule.target_register,
                    ambiguity=ambiguity,
                    require_provenance=rule.require_provenance,
                    require_counter_hypotheses=rule.require_counter_hypotheses,
                    require_checkpoint_on_issue=rule.require_checkpoint_on_issue,
                    clean_fast_path=clean_fast_path,
                    matched_rule_id=rule.rule_id,
                    rationale=rule.rationale,
                )

        return RoutingDecision(
            register_id=self.policy_set.fallback_register,
            ambiguity=ambiguity,
            require_provenance=True,
            require_counter_hypotheses=False,
            require_checkpoint_on_issue=(context.stakes == StakesLevel.HIGH),
            clean_fast_path=clean_fast_path,
            matched_rule_id="fallback",
            rationale="No specific policy rule matched; applied conservative fallback register.",
        )
