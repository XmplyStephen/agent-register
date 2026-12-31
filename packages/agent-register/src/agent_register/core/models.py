"""Core Pydantic v2 schemas for epistemic metadata, outputs, policies, and UI affordances."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize datetimes to UTC timezone-aware instances."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class StakesLevel(str, Enum):
    """Business or clinical decision stakes for the workflow."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AudienceRole(str, Enum):
    """Intended human operator role receiving the agent output."""

    DOMAIN_EXPERT = "domain_expert"
    EARLY_CAREER = "early_career"
    EXTERNAL_CUSTOMER = "external_customer"
    OPERATIONS = "operations"


class AuthorityTier(str, Enum):
    """Evidentiary authority of an upstream tool or record source."""

    SYSTEM_OF_RECORD = "system_of_record"
    CLINICAL_NOTE = "clinical_note"
    DERIVED_SUMMARY = "derived_summary"
    CACHED_FEED = "cached_feed"
    UNVERIFIED = "unverified"


class CompletenessStatus(str, Enum):
    """Whether a tool call returned full, partial, degraded, or failed data."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    DEGRADED = "degraded"
    FAILED = "failed"


class EvidenceAmbiguity(str, Enum):
    """Aggregate evidence state evaluated prior to synthesis."""

    DETERMINISTIC = "deterministic"
    INCOMPLETE = "incomplete"
    CONFLICTING = "conflicting"


class RegisterId(str, Enum):
    """Canonical enterprise agent registers."""

    SPARRING_PARTNER = "sparring_partner"
    CAREFUL_SYNTHESIZER = "careful_synthesizer"
    CRISP_OPERATOR = "crisp_operator"
    STEADY_CONCIERGE = "steady_concierge"


class DisplayMode(str, Enum):
    """Frontend visual framing directive."""

    FINAL = "final"
    WORKING_DRAFT = "working_draft"
    PROCEDURAL_LOG = "procedural_log"


class ConflictSeverity(str, Enum):
    """Severity of a detected cross-source conflict."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SourceMetadata(BaseModel):
    """Epistemic metadata attached to every upstream tool or MCP response."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, description="Unique record or tool evidence ID.")
    tool_name: str = Field(..., min_length=1, description="Originating tool or MCP endpoint name.")
    source_label: str = Field(..., min_length=1, description="Human-readable source label.")
    synced_at: datetime = Field(..., description="UTC timestamp when this data feed was synced.")
    record_timestamp: Optional[datetime] = Field(
        default=None,
        description="UTC timestamp of the underlying clinical or business record.",
    )
    ttl_seconds: Optional[int] = Field(
        default=None,
        ge=0,
        description="Maximum acceptable feed age in seconds before marking stale.",
    )
    authority_tier: AuthorityTier = Field(
        default=AuthorityTier.DERIVED_SUMMARY,
        description="Evidentiary authority classification of the source.",
    )
    completeness: CompletenessStatus = Field(
        default=CompletenessStatus.COMPLETE,
        description="Coverage state of the returned tool payload.",
    )
    error_detail: Optional[str] = Field(
        default=None,
        description="Optional error or degradation detail when completeness != complete.",
    )
    extra: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional domain-specific metadata attributes.",
    )

    @field_validator("synced_at")
    @classmethod
    def _normalize_synced_at(cls, v: datetime) -> datetime:
        return _ensure_utc(v)

    @field_validator("record_timestamp")
    @classmethod
    def _normalize_record_ts(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _ensure_utc(v) if v is not None else None

    def age_seconds(self, now: Optional[datetime] = None) -> float:
        """Seconds elapsed since the feed was last synced."""
        ref = _ensure_utc(now) if now is not None else datetime.now(timezone.utc)
        return max(0.0, (ref - self.synced_at).total_seconds())

    def is_stale(self, now: Optional[datetime] = None) -> bool:
        """Return True when synced_at exceeds ttl_seconds relative to now."""
        if self.ttl_seconds is None:
            return False
        return self.age_seconds(now) > float(self.ttl_seconds)

    def staleness_hours(self, now: Optional[datetime] = None) -> Optional[float]:
        """Return feed age in hours when stale, else None."""
        if not self.is_stale(now):
            return None
        return round(self.age_seconds(now) / 3600.0, 2)


class ToolEvidence(BaseModel):
    """Standardized epistemic envelope wrapping any upstream tool payload."""

    model_config = ConfigDict(extra="forbid")

    metadata: SourceMetadata
    payload: Any = Field(default=None, description="Raw structured or text payload from the tool.")
    summary_excerpt: Optional[str] = Field(
        default=None,
        description="Short optional excerpt suitable for inline UI provenance chips.",
    )


class ProvenanceRef(BaseModel):
    """Explicit pointer binding a claim or conflict to a captured ToolEvidence source."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1)
    source_label: str = Field(..., min_length=1)
    timestamp: datetime
    excerpt: Optional[str] = None

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, v: datetime) -> datetime:
        return _ensure_utc(v)


class VerifiedClaim(BaseModel):
    """A discrete factual claim anchored to one or more upstream provenance records."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(..., min_length=1)
    statement: str = Field(..., min_length=1)
    provenance: List[ProvenanceRef] = Field(default_factory=list)
    certainty: Literal["verified", "provisional", "uncertain"] = "verified"


class DetectedConflict(BaseModel):
    """Cross-source disagreement surfaced by the model or a deterministic validator."""

    model_config = ConfigDict(extra="forbid")

    conflict_id: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    severity: ConflictSeverity
    summary: str = Field(..., min_length=1)
    conflicting_sources: List[ProvenanceRef] = Field(default_factory=list)
    recommended_action: Optional[str] = None
    detected_by: str = Field(
        default="model",
        description="Originator: 'model' or deterministic validator ID (e.g. 'validator:clinical_meds').",
    )


class DataGap(BaseModel):
    """Explicitly surfaced staleness, partiality, or tool-failure gap."""

    model_config = ConfigDict(extra="forbid")

    gap_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    reason: Literal["stale_feed", "partial_data", "tool_failed", "missing_source"]
    description: str = Field(..., min_length=1)
    staleness_hours: Optional[float] = Field(default=None, ge=0.0)
    detected_by: str = Field(default="validator:staleness")


class AssumptionItem(BaseModel):
    """An inference made by the agent to bridge incomplete or ambiguous data."""

    model_config = ConfigDict(extra="forbid")

    assumption_id: str = Field(..., min_length=1)
    statement: str = Field(..., min_length=1)
    requires_confirmation: bool = True
    impact: Literal["low", "medium", "high"] = "medium"


class CounterHypothesis(BaseModel):
    """Opposing interpretation or failure condition required on high-stakes advisory registers."""

    model_config = ConfigDict(extra="forbid")

    hypothesis_id: str = Field(..., min_length=1)
    statement: str = Field(..., min_length=1)
    disconfirming_evidence_needed: Optional[str] = None


class EpistemicOutput(BaseModel):
    """Structured synthesis output enforced before tokens render to a human operator."""

    model_config = ConfigDict(extra="forbid")

    register_id: RegisterId
    summary: str = Field(..., min_length=1)
    verified_claims: List[VerifiedClaim] = Field(default_factory=list)
    conflicts: List[DetectedConflict] = Field(default_factory=list)
    data_gaps: List[DataGap] = Field(default_factory=list)
    assumptions: List[AssumptionItem] = Field(default_factory=list)
    counter_hypotheses: List[CounterHypothesis] = Field(default_factory=list)
    recommended_next_steps: List[str] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    """A single finding emitted by a deterministic epistemic validator."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1)
    severity: Literal["info", "warning", "error"]
    validator: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    field_path: Optional[str] = None


class ValidationReport(BaseModel):
    """Aggregate result of deterministic post-inference validation."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    issues: List[ValidationIssue] = Field(default_factory=list)
    injected_conflicts: List[DetectedConflict] = Field(default_factory=list)
    injected_data_gaps: List[DataGap] = Field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "error")


class CheckpointItem(BaseModel):
    """Active human-in-the-loop sign-off requirement rendered by the frontend."""

    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    required: bool = True
    related_conflict_ids: List[str] = Field(default_factory=list)
    related_gap_ids: List[str] = Field(default_factory=list)


class UIAffordancePayload(BaseModel):
    """Headless UI contract consumed by web/EHR/React frontends."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    register_id: RegisterId
    epistemic_status: Literal["concordant", "provisional", "conflict_detected", "degraded_evidence"]
    display_mode: DisplayMode
    conflict_banner: bool = False
    conflict_severity: Optional[ConflictSeverity] = None
    highlight_assumptions: bool = False
    checkpoint_required: bool = False
    checkpoints: List[CheckpointItem] = Field(default_factory=list)
    output: EpistemicOutput
    validation_report: ValidationReport
    source_catalog: List[SourceMetadata] = Field(default_factory=list)


class ReviewTelemetry(BaseModel):
    """Human review interaction telemetry captured to detect rubber-stamping."""

    model_config = ConfigDict(extra="forbid")

    review_duration_ms: int = Field(..., ge=0)
    assumptions_edited: int = Field(default=0, ge=0)
    checkpoints_confirmed: List[str] = Field(default_factory=list)
    override_applied: bool = False
    suspected_rubber_stamp: bool = False
    reviewer_role: Optional[AudienceRole] = None


class EpistemicAuditEvent(BaseModel):
    """Immutable audit record emitted to OpenTelemetry or JSONL audit sinks."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    event_id: str = Field(..., min_length=1)
    timestamp: datetime
    workflow_id: str = Field(..., min_length=1)
    stakes: StakesLevel
    audience_role: AudienceRole
    ambiguity: EvidenceAmbiguity
    selected_register: RegisterId
    epistemic_status: Literal["concordant", "provisional", "conflict_detected", "degraded_evidence"]
    validation_passed: bool
    retry_count: int = Field(default=0, ge=0)
    conflict_count: int = Field(default=0, ge=0)
    data_gap_count: int = Field(default=0, ge=0)
    unanchored_claim_count: int = Field(default=0, ge=0)
    checkpoint_required: bool = False
    review_telemetry: Optional[ReviewTelemetry] = None
    source_metadata: List[SourceMetadata] = Field(default_factory=list)

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, v: datetime) -> datetime:
        return _ensure_utc(v)


class RoutingContext(BaseModel):
    """Inputs evaluated by the Context Router prior to inference."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(..., min_length=1)
    stakes: StakesLevel
    audience_role: AudienceRole
    advisory_task: bool = Field(
        default=False,
        description="True for open-ended strategic/scenario tasks favoring Sparring Partner.",
    )
    procedural_task: bool = Field(
        default=False,
        description="True for deterministic ticket/ops confirmation tasks favoring Crisp Operator.",
    )
    explicit_ambiguity: Optional[EvidenceAmbiguity] = Field(
        default=None,
        description="Optional override; otherwise inferred deterministically from ToolEvidence.",
    )


class RoutingDecision(BaseModel):
    """Deterministic output of the Context Router."""

    model_config = ConfigDict(extra="forbid")

    register_id: RegisterId
    ambiguity: EvidenceAmbiguity
    require_provenance: bool
    require_counter_hypotheses: bool
    require_checkpoint_on_issue: bool
    clean_fast_path: bool = Field(
        default=False,
        description="True when evidence is fresh, complete, and conflict-free to prevent alert fatigue.",
    )
    matched_rule_id: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)


class RegisterPolicyRule(BaseModel):
    """Declarative policy rule for YAML-driven context routing."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(..., min_length=1)
    stakes: Optional[List[StakesLevel]] = None
    audience_roles: Optional[List[AudienceRole]] = None
    ambiguities: Optional[List[EvidenceAmbiguity]] = None
    advisory_task: Optional[bool] = None
    procedural_task: Optional[bool] = None
    target_register: RegisterId
    require_provenance: bool = True
    require_counter_hypotheses: bool = False
    require_checkpoint_on_issue: bool = False
    rationale: str = Field(..., min_length=1)


class RegisterPolicySet(BaseModel):
    """Ordered set of routing rules with a default fallback register."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    policy_name: str = Field(default="default-enterprise-policy")
    rules: List[RegisterPolicyRule] = Field(default_factory=list)
    fallback_register: RegisterId = RegisterId.CAREFUL_SYNTHESIZER
