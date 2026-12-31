/**
 * TypeScript contract matching schemas/v1/ui_affordance.schema.json & audit_event.schema.json.
 */

export type RegisterId =
  | "sparring_partner"
  | "careful_synthesizer"
  | "crisp_operator"
  | "steady_concierge";

export type DisplayMode = "final" | "working_draft" | "procedural_log";
export type ConflictSeverity = "low" | "medium" | "high" | "critical";
export type EpistemicStatus =
  | "concordant"
  | "provisional"
  | "conflict_detected"
  | "degraded_evidence";

export interface ProvenanceRef {
  source_id: string;
  source_label: string;
  timestamp: string;
  excerpt?: string | null;
}

export interface VerifiedClaim {
  claim_id: string;
  statement: string;
  provenance: ProvenanceRef[];
  certainty: "verified" | "provisional" | "uncertain";
}

export interface DetectedConflict {
  conflict_id: string;
  category: string;
  severity: ConflictSeverity;
  summary: string;
  conflicting_sources: ProvenanceRef[];
  recommended_action?: string | null;
  detected_by: string;
}

export interface DataGap {
  gap_id: string;
  source_id: string;
  reason: "stale_feed" | "partial_data" | "tool_failed" | "missing_source";
  description: string;
  staleness_hours?: number | null;
  detected_by: string;
}

export interface AssumptionItem {
  assumption_id: string;
  statement: string;
  requires_confirmation: boolean;
  impact: "low" | "medium" | "high";
}

export interface CounterHypothesis {
  hypothesis_id: string;
  statement: string;
  disconfirming_evidence_needed?: string | null;
}

export interface EpistemicOutput {
  register_id: RegisterId;
  summary: string;
  verified_claims: VerifiedClaim[];
  conflicts: DetectedConflict[];
  data_gaps: DataGap[];
  assumptions: AssumptionItem[];
  counter_hypotheses: CounterHypothesis[];
  recommended_next_steps: string[];
}

export interface CheckpointItem {
  checkpoint_id: string;
  label: string;
  required: boolean;
  related_conflict_ids: string[];
  related_gap_ids: string[];
}

export interface ValidationIssue {
  code: string;
  severity: "info" | "warning" | "error";
  validator: string;
  message: string;
  field_path?: string | null;
}

export interface ValidationReport {
  passed: boolean;
  issues: ValidationIssue[];
  injected_conflicts: DetectedConflict[];
  injected_data_gaps: DataGap[];
}

export interface SourceMetadata {
  source_id: string;
  tool_name: string;
  source_label: string;
  synced_at: string;
  record_timestamp?: string | null;
  ttl_seconds?: number | null;
  authority_tier: string;
  completeness: string;
  error_detail?: string | null;
}

export interface UIAffordancePayload {
  schema_version: "1.0";
  register_id: RegisterId;
  epistemic_status: EpistemicStatus;
  display_mode: DisplayMode;
  conflict_banner: boolean;
  conflict_severity?: ConflictSeverity | null;
  highlight_assumptions: boolean;
  checkpoint_required: boolean;
  checkpoints: CheckpointItem[];
  output: EpistemicOutput;
  validation_report: ValidationReport;
  source_catalog: SourceMetadata[];
}

export interface ReviewTelemetry {
  review_duration_ms: number;
  assumptions_edited: number;
  checkpoints_confirmed: string[];
  override_applied: boolean;
  suspected_rubber_stamp: boolean;
}
