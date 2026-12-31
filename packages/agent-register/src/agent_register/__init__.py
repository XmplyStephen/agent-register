"""Agent Register: Epistemic governance and provenance middleware for enterprise AI agents."""

from __future__ import annotations

from agent_register.core.affordances import compile_ui_affordance
from agent_register.core.enforcer import EnforcerResult, EpistemicEnforcer
from agent_register.core.models import (
    AssumptionItem,
    AudienceRole,
    AuthorityTier,
    CheckpointItem,
    CompletenessStatus,
    ConflictSeverity,
    CounterHypothesis,
    DataGap,
    DetectedConflict,
    DisplayMode,
    EpistemicAuditEvent,
    EpistemicOutput,
    EvidenceAmbiguity,
    ProvenanceRef,
    RegisterId,
    RegisterPolicyRule,
    RegisterPolicySet,
    ReviewTelemetry,
    RoutingContext,
    RoutingDecision,
    SourceMetadata,
    StakesLevel,
    ToolEvidence,
    UIAffordancePayload,
    ValidationIssue,
    ValidationReport,
    VerifiedClaim,
)
from agent_register.core.policy import ContextRouter
from agent_register.core.registers import REGISTER_CATALOG, RegisterSpec, get_register_spec
from agent_register.core.telemetry import AuditLogger, build_audit_event

__version__ = "0.1.0"

__all__ = [
    "AssumptionItem",
    "AudienceRole",
    "AuditLogger",
    "AuthorityTier",
    "CheckpointItem",
    "CompletenessStatus",
    "ConflictSeverity",
    "ContextRouter",
    "CounterHypothesis",
    "DataGap",
    "DetectedConflict",
    "DisplayMode",
    "EnforcerResult",
    "EpistemicAuditEvent",
    "EpistemicEnforcer",
    "EpistemicOutput",
    "EvidenceAmbiguity",
    "ProvenanceRef",
    "REGISTER_CATALOG",
    "RegisterId",
    "RegisterPolicyRule",
    "RegisterPolicySet",
    "RegisterSpec",
    "ReviewTelemetry",
    "RoutingContext",
    "RoutingDecision",
    "SourceMetadata",
    "StakesLevel",
    "ToolEvidence",
    "UIAffordancePayload",
    "ValidationIssue",
    "ValidationReport",
    "VerifiedClaim",
    "__version__",
    "build_audit_event",
    "compile_ui_affordance",
    "get_register_spec",
]
